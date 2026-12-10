"""The HTTP service with a stand-in for the school: limits, error mapping, and the two
guarantees the page makes: nothing personal in the logs, nothing personal in the responses."""
import argparse
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))

import school  # noqa: E402
import service  # noqa: E402

USERNAME, PASSWORD = "E20260001", "S3cret!"
GOOD = ("2026-2027-1", {"GG61015": "课程甲"})
QUERY = "/examprediction/api/courses"
SCHEDULE = {"schema_version": 1, "semester": "2026-2027-1", "generated_at": "2026-12-10T03:36:14+08:00",
            "complete": False, "missing": ["2026-12-03:2"], "count": 1,
            "courses": [{"code": "GG61015", "base_code": "GG61015", "name": "课程甲",
                         "date": "2027-01-12", "start": "08:00", "end": "09:40"}]}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


OPENER = urllib.request.build_opener(_NoRedirect())


def send(port, method, path, body=None, ip="10.0.0.1", extra=None):
    headers = {"X-Forwarded-For": ip, "Content-Type": "application/json"}
    headers.update(extra or {})
    request = urllib.request.Request("http://127.0.0.1:%d%s" % (port, path), data=body, method=method,
                                     headers=headers)
    try:
        with OPENER.open(request, timeout=10) as response:
            return response.status, response.headers, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.headers, error.read()


def call(port, path, username=USERNAME, password=PASSWORD, ip="10.0.0.1"):
    body = json.dumps({"username": username, "password": password}).encode("utf-8")
    return send(port, "POST", path, body, ip)


def error_code(body):
    return json.loads(body)["error"]["code"]


class StandIn:
    """Replaces the school: records what it was asked and answers with a fixed outcome,
    refusing one chosen wrong password so failure branches can be exercised."""

    def __init__(self, outcome, reject=None):
        self.outcome = outcome
        self.reject = reject
        self.seen = []
        self.entered = threading.Event()
        self.gate = threading.Event()
        self.gate.set()

    def __call__(self, account, secret):
        self.seen.append((account, secret))
        self.entered.set()
        self.gate.wait(10)
        if secret == self.reject:
            raise school.InvalidCredentials()
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


class ServiceCase(unittest.TestCase):
    def start(self, fetcher=None, **overrides):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        with open(os.path.join(folder.name, "exam_schedule.json"), "w", encoding="utf-8") as handle:
            json.dump(SCHEDULE, handle)
        values = dict(host="127.0.0.1", port=0, schedule_dir=folder.name, source_url="", rate_limit=3,
                      rate_window=600, max_inflight=1, account_fails=2, account_block=1800,
                      pause_after=3, pause_seconds=600)
        values.update(overrides)
        self.lines = []
        server = service.make_server(argparse.Namespace(**values), fetcher=fetcher,
                                     log=lambda event, **fields: self.lines.append((event, fields)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server, server.server_address[1]

    def answering(self, **overrides):
        def fetcher(account, secret):
            if secret == PASSWORD:
                return GOOD
            raise school.InvalidCredentials()

        return self.start(fetcher, **overrides)


class Pages(ServiceCase):
    def test_root_redirects_to_the_page(self):
        _, port = self.answering()
        status, headers, _ = send(port, "GET", "/")
        self.assertEqual((status, headers["Location"]), (302, "/examprediction"))
        self.assertEqual(headers["Cache-Control"], "no-store")
        status, headers, _ = send(port, "GET", "/examprediction/")
        self.assertEqual((status, headers["Location"]), (308, "/examprediction"))

    def test_security_headers_travel_with_every_response(self):
        _, port = self.answering()
        _, headers, _ = send(port, "GET", "/examprediction")
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(headers["Referrer-Policy"], "no-referrer")
        self.assertEqual(headers["X-Frame-Options"], "DENY")
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        self.assertIn("img-src 'self'", headers["Content-Security-Policy"])
        self.assertIn("max-age=31536000", headers["Strict-Transport-Security"])

    def test_images_are_served_as_png(self):
        _, port = self.answering()
        for name in ("logo-light.png", "logo-dark.png", "ahutong.png", "ahutong-dark.png"):
            status, headers, body = send(port, "GET", "/examprediction/" + name)
            self.assertEqual(status, 200, name)
            self.assertTrue(headers["Content-Type"].startswith("image/png"), name)
            self.assertEqual(body[:8], b"\x89PNG\r\n\x1a\n", name)
        self.assertEqual(send(port, "GET", "/examprediction/logo-missing.png")[0], 404)

    def test_success_icon_is_served_as_green_svg(self):
        _, port = self.answering()
        status, headers, body = send(port, "GET", "/examprediction/success.svg")
        self.assertEqual(status, 200)
        self.assertTrue(headers["Content-Type"].startswith("image/svg+xml"))
        self.assertIn(b'stroke="#16A34A"', body)
        self.assertNotIn(b"#333", body)
        self.assertNotIn(b"<script", body.lower())
        self.assertNotIn(b"href=", body)

    def test_page_has_both_entries_and_no_leftover_placeholder(self):
        _, port = self.answering()
        status, headers, body = send(port, "GET", "/examprediction")
        text = body.decode("utf-8")
        self.assertEqual(status, 200)
        self.assertTrue(headers["Content-Type"].startswith("text/html"))
        for needle in ("智慧安大登录", "课表JSON登录", "密码仅用于本次查询，不做保存", "数据只在本机解析，不上传"):
            self.assertIn(needle, text)
        self.assertNotIn("__SOURCE_URL__", text)
        self.assertIn('data-source=""', text)
        self.assertNotIn("·", text)
        # Branding: the name with its logo, and no "unofficial" kicker any more.
        self.assertIn("<span>安大通Web</span>", text)
        self.assertLess(text.index("<picture>"), text.index("<span>安大通Web</span>"), "logo must come first")
        self.assertNotIn("非官方", text)
        self.assertIn('srcset="/examprediction/logo-dark.png"', text)
        self.assertIn('src="/examprediction/logo-light.png"', text)
        self.assertIn('<link rel="icon" type="image/png" href="/examprediction/logo-light.png">', text)
        self.assertNotIn("box-shadow: 0 0 0 0.5px", text)
        self.assertNotIn("--tile-line", text)
        # A centred block promoting the AHUTong app sits under whichever view is shown.
        self.assertIn('<section class="promo" id="promo" hidden>', text)
        self.assertIn('<img class="promo__badge" src="/examprediction/success.svg"', text)
        for needle in ("Powered By 安大通", "安大通，安徽大学生活一站式App", "了解详情与Android下载", "iOS与鸿蒙下载",
                       ">1006203134<", 'id="download" hidden', 'id="groupCopy"', 'id="downloadClose"'):
            self.assertIn(needle, text)
        self.assertIn('href="https://openahu.org/projects/ahutong/" target="_blank" rel="noopener"', text)
        self.assertIn('srcset="/examprediction/ahutong-dark.png"', text)
        self.assertIn('src="/examprediction/ahutong.png"', text)
        # Every mode opens from a button dialog; the JSON dialog carries the five-step guide.
        self.assertIn('<div class="consent" id="accountDialog" hidden>', text)
        self.assertIn('<div class="consent" id="jsonDialog" hidden>', text)
        self.assertIn('<ol class="steps" id="steps">', text)
        self.assertIn("get-data?semesterId=...", text)
        self.assertIn('placeholder="在此粘贴"', text)
        self.assertNotIn("粘贴 get-data 的返回内容", text)
        # Nothing can be used before the visitor ticks and confirms the policy on this visit.
        self.assertIn('<section class="entry" id="entry" hidden>', text)
        self.assertIn('id="consent" hidden', text)
        self.assertIn('id="consentAccept" disabled', text)
        for needle in ("我已阅读并同意", "同意并继续", "不同意", 'href="/examprediction/privacy"'):
            self.assertIn(needle, text)
        # The three modes are buttons; guest search opens in its own dialog.
        self.assertIn('id="openAccount" type="button">智慧安大登录</button>', text)
        self.assertIn('id="openJson" type="button">课表JSON登录</button>', text)
        self.assertIn('id="guestButton" type="button">访客登录</button>', text)
        self.assertIn('<div class="consent" id="guestDialog" hidden>', text)
        self.assertIn('placeholder="搜索课程名或课程号"', text)
        self.assertIn('data-close="guestDialog"', text)
        self.assertIn('<a href="/examprediction/privacy">隐私政策</a>', text)
        self.assertIn("<a id=\"source\" target=\"_blank\" rel=\"noopener\" hidden>开源仓库</a>", text)

    def test_privacy_page(self):
        _, port = self.answering()
        status, headers, body = send(port, "GET", "/examprediction/privacy")
        text = body.decode("utf-8")
        self.assertEqual(status, 200)
        self.assertTrue(headers["Content-Type"].startswith("text/html"))
        self.assertEqual(headers["Cache-Control"], "no-cache")
        self.assertIn("<h1>安大通 考试预测（网页版）隐私政策</h1>", text)
        self.assertIn("我已阅读并同意", text)
        self.assertIn("返回考试预测", text)

    def test_source_link_only_for_an_https_repository(self):
        _, port = self.answering(source_url="https://github.com/OpenAHU/ahutong-exam-web")
        body = send(port, "GET", "/examprediction")[2].decode("utf-8")
        self.assertIn('data-source="https://github.com/OpenAHU/ahutong-exam-web"', body)
        _, port = self.answering(source_url="javascript:alert(1)")
        self.assertIn('data-source=""', send(port, "GET", "/examprediction")[2].decode("utf-8"))

    def test_schedule_is_public_and_reread_when_the_file_changes(self):
        server, port = self.answering()
        status, headers, body = send(port, "GET", "/examprediction/api/schedule")
        self.assertEqual((status, json.loads(body)), (200, SCHEDULE))
        self.assertEqual(headers["Cache-Control"], "public, max-age=300")
        changed = dict(SCHEDULE, courses=SCHEDULE["courses"] * 2, count=2)
        with open(server.app.schedule_path, "w", encoding="utf-8") as handle:
            json.dump(changed, handle)
        self.assertEqual(json.loads(send(port, "GET", "/examprediction/api/schedule")[2]), changed)

    def test_broken_schedule_is_reported_not_served(self):
        server, port = self.answering()
        with open(server.app.schedule_path, "w", encoding="utf-8") as handle:
            handle.write("{half written")
        status, _, body = send(port, "GET", "/examprediction/api/schedule")
        self.assertEqual((status, error_code(body)), (503, "SCHEDULE_UNAVAILABLE"))

    def test_script_health_and_unknown_paths(self):
        _, port = self.answering()
        self.assertEqual(send(port, "GET", "/examprediction/match.js")[0], 200)
        self.assertEqual(json.loads(send(port, "GET", "/healthz")[2]), {"ok": True})
        self.assertEqual(send(port, "GET", "/examprediction/nope")[0], 404)
        self.assertEqual(send(port, "POST", "/api/courses", b"{}")[0], 404)


class Queries(ServiceCase):
    def test_success_returns_course_codes_only(self):
        _, port = self.answering()
        status, headers, body = call(port, QUERY)
        self.assertEqual(status, 200)
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(json.loads(body), {"ok": True, "semester": "2026-2027-1",
                                            "courses": [{"code": "GG61015", "name": "课程甲"}]})
        text = body.decode("utf-8")
        self.assertNotIn(USERNAME, text)
        self.assertNotIn(PASSWORD, text)

    def test_wrong_password(self):
        _, port = self.answering()
        status, _, body = call(port, QUERY, password="nope")
        self.assertEqual(status, 400)
        self.assertEqual(error_code(body), "INVALID_CREDENTIALS")
        self.assertEqual(json.loads(body)["error"]["message"], service.MESSAGES["INVALID_CREDENTIALS"])

    def test_malformed_requests_never_reach_the_school(self):
        fetcher = StandIn(GOOD)
        _, port = self.start(fetcher, rate_limit=20)
        bad = [b"", b"{", b"[]", b"{}", b'{"username":"a"}', b'{"username":"a","password":""}',
               b'{"username":"","password":"x"}', b'{"username":"a\\tb","password":"x"}',
               b'{"username":"a","password":"' + b"x" * 129 + b'"}',
               json.dumps({"username": "a", "password": 123}).encode("utf-8")]
        for body in bad:
            self.assertEqual(send(port, "POST", QUERY, body)[0], 400, body)
        oversized = send(port, "POST", QUERY, b"{}", extra={"Content-Length": "5000"})
        self.assertEqual(oversized[0], 413)
        self.assertEqual(fetcher.seen, [])

    def test_logs_hold_nothing_personal(self):
        fetcher = StandIn(GOOD, reject="wrong-one")
        _, port = self.start(fetcher)
        call(port, QUERY, password="wrong-one")
        call(port, QUERY)
        text = json.dumps(self.lines, ensure_ascii=False, default=str)
        for needle in (USERNAME, PASSWORD, "wrong-one", "课程甲", "10.0.0.1"):
            self.assertNotIn(needle, text)
        self.assertIn('"query"', text)
        self.assertEqual([fields["ok"] for event, fields in self.lines if event == "query"], [False, True])

    def test_per_ip_rate_limit(self):
        fetcher = StandIn(GOOD)
        _, port = self.start(fetcher, rate_limit=3)
        for _ in range(3):
            self.assertEqual(call(port, QUERY)[0], 200)
        status, _, body = call(port, QUERY)
        self.assertEqual((status, error_code(body)), (429, "RATE_LIMITED"))
        self.assertEqual(call(port, QUERY, ip="10.0.0.9")[0], 200)
        self.assertEqual(len(fetcher.seen), 4)

    def test_account_is_locked_after_repeated_failures(self):
        fetcher = StandIn(GOOD, reject="bad")
        _, port = self.start(fetcher, rate_limit=10)
        for _ in range(2):
            call(port, QUERY, password="bad")
        status, _, body = call(port, QUERY)
        self.assertEqual((status, error_code(body)), (429, "ACCOUNT_BLOCKED"))
        status, _, body = call(port, QUERY, ip="10.0.0.9")
        self.assertEqual(error_code(body), "ACCOUNT_BLOCKED")
        self.assertEqual(len(fetcher.seen), 2)
        self.assertEqual(call(port, QUERY, username="E20260009")[0], 200)

    def test_concurrent_logins_are_capped(self):
        fetcher = StandIn(GOOD)
        fetcher.gate.clear()
        _, port = self.start(fetcher, max_inflight=1)
        outcome = {}

        def first():
            outcome["status"] = call(port, QUERY)[0]

        thread = threading.Thread(target=first, daemon=True)
        thread.start()
        self.assertTrue(fetcher.entered.wait(10))
        status, _, body = call(port, QUERY, ip="10.0.0.2")
        self.assertEqual((status, error_code(body)), (429, "RATE_LIMITED"))
        fetcher.gate.set()
        thread.join(10)
        self.assertEqual(outcome["status"], 200)

    def test_service_pauses_after_repeated_upstream_failures(self):
        fetcher = StandIn(school.UpstreamUnavailable("x"))
        _, port = self.start(fetcher, rate_limit=10, pause_after=3)
        for _ in range(3):
            status, _, body = call(port, QUERY)
            self.assertEqual((status, error_code(body)), (503, "UPSTREAM_UNAVAILABLE"))
        status, _, body = call(port, QUERY)
        self.assertEqual((status, error_code(body)), (503, "SERVICE_PAUSED"))
        self.assertEqual(len(fetcher.seen), 3)

    def test_unexpected_errors_are_reported_without_details(self):
        fetcher = StandIn(RuntimeError("boom " + PASSWORD))
        _, port = self.start(fetcher)
        status, _, body = call(port, QUERY)
        self.assertEqual((status, error_code(body)), (503, "UPSTREAM_UNAVAILABLE"))
        self.assertNotIn("boom", json.dumps(self.lines, default=str))


if __name__ == "__main__":
    unittest.main()
