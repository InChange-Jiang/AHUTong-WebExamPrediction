#!/usr/bin/env python3
"""Exam-prediction web service.

Serves the page, the public exam schedule, and one endpoint that logs a student in and returns
the course codes of the current timetable, nothing else. There is no database and no file
written: credentials live on the stack of a single request and the school's cookies in a cookie
jar that is dropped when the request ends.
"""
import argparse
import html
import json
import os
import signal
import sys
import threading
import time
import urllib.parse
from collections import deque
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import school

BASE = "/examprediction"
HERE = os.path.dirname(os.path.abspath(__file__))
MAX_BODY = 4096
CST = timezone(timedelta(hours=8))
MESSAGES = {
    "BAD_REQUEST": "请求无效",
    "INVALID_CREDENTIALS": "账号或密码错误",
    "VERIFICATION_REQUIRED": "学校要求安全验证，暂时无法查询",
    "PROTOCOL_CHANGED": "教务系统有变动，暂时无法查询",
    "UPSTREAM_UNAVAILABLE": "教务系统暂时不可用，请稍后再试",
    "RATE_LIMITED": "查询太频繁，请稍后再试",
    "ACCOUNT_BLOCKED": "该账号连续失败次数过多，请半小时后再试",
    "SERVICE_PAUSED": "服务暂时不可用，请稍后再试",
    "SCHEDULE_UNAVAILABLE": "预测数据暂时不可用，请稍后再试",
    "NOT_FOUND": "Not found",
}
STATUS = {
    "BAD_REQUEST": 400, "INVALID_CREDENTIALS": 400, "RATE_LIMITED": 429, "ACCOUNT_BLOCKED": 429,
    "NOT_FOUND": 404,
}
# Failures that say the school, not the student, is the problem; enough of them in a row pauses
# proxy login so the nightly aggregator on the same egress IP is not put at risk.
UPSTREAM_CODES = ("UPSTREAM_UNAVAILABLE", "VERIFICATION_REQUIRED", "PROTOCOL_CHANGED")
HEADERS = (
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "no-referrer"),
    ("X-Frame-Options", "DENY"),
    ("Strict-Transport-Security", "max-age=31536000"),
    ("Content-Security-Policy",
     "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self'; "
     "connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"),
)


def error_body(code):
    return {"ok": False, "error": {"code": code, "message": MESSAGES[code]}}


def _ms(started):
    return int((time.time() - started) * 1000)


def stdout_log(event, **fields):
    """One JSON line per event, stamped in Beijing time whatever the container clock is set to.
    Callers pass whitelisted fields only: never credentials or anything read from the timetable."""
    record = {"ts": datetime.now(CST).strftime("%Y-%m-%dT%H:%M:%S%z"), "event": event}
    record.update(fields)
    print(json.dumps(record, ensure_ascii=False), flush=True)


class Limits:
    """In-memory guards: per-IP rate, per-account lockout, a concurrency cap and a pause switch."""

    def __init__(self, config):
        self.config = config
        self.lock = threading.Lock()
        self.hits = {}
        self.accounts = {}
        self.inflight = 0
        self.upstream_failures = 0
        self.paused_until = 0.0

    @staticmethod
    def _prune(table, keep):
        if len(table) > 10000:
            for key in [key for key, value in table.items() if not keep(value)]:
                del table[key]

    def admit(self, ip, account):
        """Return an error code, or None after taking one of the inflight slots (release it after)."""
        now = time.time()
        with self.lock:
            if now < self.paused_until:
                return "SERVICE_PAUSED"
            window = self.hits.setdefault(ip, deque())
            while window and window[0] <= now - self.config.rate_window:
                window.popleft()
            if len(window) >= self.config.rate_limit:
                return "RATE_LIMITED"
            record = self.accounts.get(account)
            if record and now < record[1]:
                return "ACCOUNT_BLOCKED"
            if self.inflight >= self.config.max_inflight:
                return "RATE_LIMITED"
            window.append(now)
            self.inflight += 1
            self._prune(self.hits, bool)
            self._prune(self.accounts, lambda value: value[1] > now)
            return None

    def release(self):
        with self.lock:
            self.inflight = max(0, self.inflight - 1)

    def outcome(self, account, code):
        with self.lock:
            if code == "INVALID_CREDENTIALS":
                fails = (self.accounts.get(account) or [0, 0.0])[0] + 1
                blocked = time.time() + self.config.account_block if fails >= self.config.account_fails else 0.0
                self.accounts[account] = [fails, blocked]
            elif code is None:
                self.accounts.pop(account, None)
            if code in UPSTREAM_CODES:
                self.upstream_failures += 1
                if self.upstream_failures >= self.config.pause_after:
                    self.paused_until = time.time() + self.config.pause_seconds
            else:
                self.upstream_failures = 0


class App:
    def __init__(self, config, fetcher=None, log=None):
        self.config = config
        self.fetcher = fetcher or school.fetch_courses
        self.log = log or stdout_log
        self.limits = Limits(config)
        source = config.source_url if str(config.source_url).startswith("https://") else ""
        with open(os.path.join(HERE, "index.html"), encoding="utf-8") as handle:
            self.page = handle.read().replace("__SOURCE_URL__", html.escape(source, quote=True)).encode("utf-8")
        with open(os.path.join(HERE, "match.js"), "rb") as handle:
            self.match_js = handle.read()
        with open(os.path.join(HERE, "privacy.html"), "rb") as handle:
            self.privacy_page = handle.read()
        # The logo ships as an opaque tile on a white and on a black ground; the page picks
        # the one that matches the visitor's colour scheme. Same for the AHUTong icon.
        self.assets = {}
        for name, kind in (("logo-light.png", "image/png"), ("logo-dark.png", "image/png"),
                           ("ahutong.png", "image/png"), ("ahutong-dark.png", "image/png"),
                           ("success.svg", "image/svg+xml")):
            with open(os.path.join(HERE, name), "rb") as handle:
                self.assets[BASE + "/" + name] = (handle.read(), kind)
        self.schedule_path = os.path.join(config.schedule_dir, "exam_schedule.json")
        self._schedule_stamp = None
        self._schedule_body = None
        self._schedule_lock = threading.Lock()

    def schedule(self):
        """The public prediction JSON, re-read whenever the aggregator replaces the file."""
        with self._schedule_lock:
            try:
                stat = os.stat(self.schedule_path)
                stamp = (stat.st_mtime_ns, stat.st_size)
                if stamp != self._schedule_stamp:
                    with open(self.schedule_path, "rb") as handle:
                        body = handle.read()
                    json.loads(body)
                    self._schedule_stamp, self._schedule_body = stamp, body
                return self._schedule_body
            except (OSError, ValueError):
                return None

    def query(self, ip, credentials):
        username, password = credentials
        rejected = self.limits.admit(ip, username)
        if rejected:
            self.log("rejected", code=rejected)
            return STATUS.get(rejected, 503), error_body(rejected)
        started = time.time()
        try:
            semester, courses = self.fetcher(username, password)
        except school.SchoolError as error:
            self.log("query", ok=False, code=error.code, detail=str(error)[:40], ms=_ms(started))
            self.limits.outcome(username, error.code)
            return error.status, error_body(error.code)
        except Exception as error:
            self.log("query", ok=False, code="INTERNAL", detail=type(error).__name__, ms=_ms(started))
            self.limits.outcome(username, "UPSTREAM_UNAVAILABLE")
            return 503, error_body("UPSTREAM_UNAVAILABLE")
        finally:
            self.limits.release()
        self.limits.outcome(username, None)
        ordered = [{"code": code, "name": courses[code]} for code in sorted(courses)]
        self.log("query", ok=True, courses=len(ordered), ms=_ms(started))
        return 200, {"ok": True, "semester": semester, "courses": ordered}


def parse_credentials(raw):
    try:
        data = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    username, password = data.get("username"), data.get("password")
    if not isinstance(username, str) or not isinstance(password, str):
        return None
    username = username.strip()
    if not username or len(username) > 64 or not password or len(password) > 128:
        return None
    if any(ord(char) < 33 for char in username):
        return None
    return username, password


def make_handler(app):
    class Handler(BaseHTTPRequestHandler):
        server_version = "exam-web"
        sys_version = ""
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            pass

        def _head(self, status, content_type, length, cache, location=None):
            self.send_response(status)
            if location:
                self.send_header("Location", location)
            if content_type:
                self.send_header("Content-Type", content_type)
            if length is not None:
                self.send_header("Content-Length", str(length))
            self.send_header("Cache-Control", cache)
            for name, value in HEADERS:
                self.send_header(name, value)
            self.end_headers()

        def _send(self, status, body, content_type, cache):
            self._head(status, content_type, len(body), cache)
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, status, payload, cache="no-store"):
            self._send(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                       "application/json; charset=utf-8", cache)

        def client_ip(self):
            forwarded = self.headers.get("X-Forwarded-For", "")
            return forwarded.split(",")[-1].strip() if forwarded else self.client_address[0]

        def do_GET(self):
            path = urllib.parse.urlsplit(self.path).path
            if path == "/":
                self._head(302, None, 0, "no-store", location=BASE)
            elif path == BASE + "/":
                self._head(308, None, 0, "no-store", location=BASE)
            elif path == BASE:
                self._send(200, app.page, "text/html; charset=utf-8", "no-cache")
            elif path == BASE + "/privacy":
                self._send(200, app.privacy_page, "text/html; charset=utf-8", "no-cache")
            elif path in app.assets:
                self._send(200, app.assets[path][0], app.assets[path][1], "no-cache")
            elif path == BASE + "/match.js":
                self._send(200, app.match_js, "text/javascript; charset=utf-8", "no-cache")
            elif path == BASE + "/api/schedule":
                body = app.schedule()
                if body is None:
                    self._json(503, error_body("SCHEDULE_UNAVAILABLE"))
                else:
                    self._send(200, body, "application/json; charset=utf-8", "public, max-age=300")
            elif path == "/healthz":
                self._json(200, {"ok": True})
            else:
                self._json(404, error_body("NOT_FOUND"))

        do_HEAD = do_GET

        def do_POST(self):
            if urllib.parse.urlsplit(self.path).path != BASE + "/api/courses":
                return self._json(404, error_body("NOT_FOUND"))
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                return self._json(400, error_body("BAD_REQUEST"))
            if length <= 0 or length > MAX_BODY:
                return self._json(413 if length > MAX_BODY else 400, error_body("BAD_REQUEST"))
            credentials = parse_credentials(self.rfile.read(length))
            if credentials is None:
                return self._json(400, error_body("BAD_REQUEST"))
            status, payload = app.query(self.client_ip(), credentials)
            self._json(status, payload)

    return Handler


def make_server(config, fetcher=None, log=None):
    app = App(config, fetcher=fetcher, log=log)
    server = ThreadingHTTPServer((config.host, config.port), make_handler(app))
    server.app = app
    return server


def build_config(argv=None):
    parser = argparse.ArgumentParser(description="Exam-prediction web service.")
    parser.add_argument("--host", default=os.environ.get("HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8787")))
    parser.add_argument("--schedule-dir", default=os.environ.get("SCHEDULE_DIR", "/data"),
                        help="directory holding exam_schedule.json (mounted read-only)")
    parser.add_argument("--source-url", default=os.environ.get("SOURCE_URL", ""),
                        help="https URL of the public source repository shown in the page footer")
    parser.add_argument("--rate-limit", type=int, default=5, help="logins per IP per window")
    parser.add_argument("--rate-window", type=int, default=600)
    parser.add_argument("--max-inflight", type=int, default=3, help="proxy logins at the same time")
    parser.add_argument("--account-fails", type=int, default=3, help="wrong passwords before an account is blocked")
    parser.add_argument("--account-block", type=int, default=1800)
    parser.add_argument("--pause-after", type=int, default=5, help="consecutive upstream failures before a pause")
    parser.add_argument("--pause-seconds", type=int, default=600)
    return parser.parse_args(argv)


def main(argv=None):
    config = build_config(argv)
    server = make_server(config)

    def stop(*_):
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    stdout_log("start", port=config.port, rate_limit=config.rate_limit, rate_window=config.rate_window,
               max_inflight=config.max_inflight, pause_after=config.pause_after,
               source=bool(config.source_url))
    try:
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == "__main__":
    sys.exit(main())
