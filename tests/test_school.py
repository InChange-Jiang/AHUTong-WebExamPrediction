"""The login flow against a scripted school: no network, and a check that the password itself
never appears in anything sent anywhere except inside the cipher."""
import io
import json
import os
import sys
import unittest
import urllib.error
import urllib.parse

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))

import school  # noqa: E402
from cas_des import str_enc  # noqa: E402

ACCOUNT, SECRET = "E20260001", "S3cret!"
ENTRY = "https://jw.ahu.edu.cn/student/sso/login"
CAS_LOGIN = "https://one.ahu.edu.cn/cas/login?service=https%3A%2F%2Fjw.ahu.edu.cn%2Fstudent%2Fsso%2Flogin"
LOGIN_PAGE = ('<form id="loginForm" action="/cas/login?service=https%3A%2F%2Fjw.ahu.edu.cn%2Fstudent%2Fsso%2Flogin"'
              ' method="post"><input type="hidden" name="lt" value="LT-1"/>'
              '<input type="hidden" name="execution" value="e1s1"/><input name="username"/>'
              '<input name="password" type="password"/></form>')
COURSE_TABLE_PAGE = (
    " x ]' ); var currentSemester = {'approvedYear':'2026','calendarAssoc':{'id':1},'code':'26271',"
    "'endDate':{'dayOfMonth':24,'chronology':{'zone':{'ID':'UTC'}}},'name':'2026-2027-1','id':132};"
    "var semesterId = currentSemester.id;"
)
PRINT_DATA = {"studentTableVms": [{"name": "测试学生", "adminclass": "某班", "activities": [
    {"courseCode": "GG61015", "lessonCode": "(2026-2027-1)-GG61015.001", "courseName": "课程甲", "weekIndexes": [1, 2]},
    {"courseCode": "GG61015", "lessonCode": "(2026-2027-1)-GG61015.001", "courseName": "课程甲", "weekIndexes": [3]},
    {"courseCode": "", "lessonCode": "202620271-ZH35204.016", "courseName": "课程乙", "weekIndexes": [1]},
    {"courseCode": "GG64042", "lessonCode": "", "courseName": "课程丙", "weekIndexes": [1]},
    {"courseCode": "GG18002", "lessonCode": "", "courseName": "没有排课周的课程", "weekIndexes": []},
]}]}
EXPECTED = {"GG61015": "课程甲", "ZH35204": "课程乙", "GG64042": "课程丙"}


class Reply:
    def __init__(self, url, status, body):
        self.url, self.status, self.headers = url, status, {}
        self.body = body if isinstance(body, bytes) else body.encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def geturl(self):
        return self.url

    def read(self):
        return self.body


def http_error(request, code, location=None):
    return urllib.error.HTTPError(request.full_url, code, "x", {"Location": location} if location else {},
                                  io.BytesIO(b""))


class FakeSchool:
    """Answers by path, mirroring the real redirect chain. `calls` records every request."""

    def __init__(self, entry=200, device="ok", login="ok", table=200, evil_redirect=False, no_lt=False):
        self.entry, self.device, self.login, self.table = entry, device, login, table
        self.evil_redirect, self.no_lt = evil_redirect, no_lt
        self.calls = []
        self.logged_in = False

    def __call__(self, request, timeout=None):
        url = request.full_url
        path = urllib.parse.urlsplit(url).path
        self.calls.append((request.get_method(), url, request.data))
        if path == "/student/sso/login":
            if self.entry == 412:
                raise http_error(request, 412)
            if self.evil_redirect:
                raise http_error(request, 302, "https://evil.example/steal")
            if self.logged_in:
                raise http_error(request, 302, "https://jw.ahu.edu.cn/student/home")
            raise http_error(request, 302, CAS_LOGIN)
        if path == "/student/home":
            return Reply(url, 200, "<html>home</html>")
        if path == "/cas/login":
            if request.get_method() == "POST":
                if self.login == "ok":
                    self.logged_in = True
                    raise http_error(request, 302, ENTRY + "?ticket=ST-1")
                return Reply(url, 200, LOGIN_PAGE)
            page = LOGIN_PAGE.replace(' value="LT-1"', ' value=""') if self.no_lt else LOGIN_PAGE
            return Reply(url, 200, page)
        if path == "/cas/device":
            form = urllib.parse.parse_qs(request.data.decode("ascii"))
            info = "ok" if form.get("method") == ["bind2"] else self.device
            return Reply(url, 200, json.dumps({"info": info}))
        if path == "/student/for-std/course-table":
            return Reply(url, 200, COURSE_TABLE_PAGE)
        if path.startswith("/student/for-std/course-table/semester/"):
            return Reply(url, self.table, json.dumps(PRINT_DATA) if self.table == 200 else "oops")
        raise AssertionError("unexpected request: %s" % path)


def run(fake, account=ACCOUNT, secret=SECRET):
    return school.fetch_courses(account, secret, client=school.Client(fake))


def form_of(call):
    return urllib.parse.parse_qs(call[2].decode("ascii"))


class LoginFlow(unittest.TestCase):
    def test_success_sends_the_password_only_inside_the_cipher(self):
        fake = FakeSchool()
        semester, codes = run(fake)
        self.assertEqual(semester, "2026-2027-1")
        self.assertEqual(codes, EXPECTED)

        for method, url, data in fake.calls:
            parts = urllib.parse.urlsplit(url)
            self.assertEqual(parts.scheme, "https", url)
            self.assertIn(parts.hostname, school.ALLOWED_HOSTS, url)
            blob = url + " " + (data.decode("ascii") if data else "")
            self.assertNotIn(SECRET, blob)
            self.assertNotIn(ACCOUNT, blob)

        posts = [call for call in fake.calls if call[0] == "POST"]
        self.assertEqual([urllib.parse.urlsplit(url).path for _, url, _ in posts], ["/cas/device", "/cas/login"])
        self.assertTrue(all(url.startswith("https://one.ahu.edu.cn/cas/") for _, url, _ in posts))
        login = form_of(posts[1])
        self.assertEqual(login["lt"], ["LT-1"])
        self.assertEqual(login["execution"], ["e1s1"])
        self.assertEqual(login["_eventId"], ["submit"])
        self.assertEqual(login["ul"], [str(len(ACCOUNT))])
        self.assertEqual(login["pl"], [str(len(SECRET))])
        self.assertEqual(login["rsa"], [str_enc(ACCOUNT + SECRET + "LT-1", "1", "2", "3")])

    def test_input_is_trimmed_before_the_lengths_are_taken(self):
        fake = FakeSchool()
        self.assertEqual(run(fake, "  " + ACCOUNT + " ", " " + SECRET + "\n")[1], EXPECTED)
        login = form_of([call for call in fake.calls if call[0] == "POST"][1])
        self.assertEqual((login["ul"], login["pl"]), ([str(len(ACCOUNT))], [str(len(SECRET))]))

    def test_new_device_is_bound_without_being_saved(self):
        fake = FakeSchool(device="unbind")
        self.assertEqual(run(fake)[1], EXPECTED)
        devices = [form_of(call) for call in fake.calls if urllib.parse.urlsplit(call[1]).path == "/cas/device"]
        self.assertEqual([form["method"] for form in devices], [["login"], ["bind2"]])
        self.assertEqual(devices[1]["saveDevice"], ["0"])

    def test_wrong_password_reported_by_the_device_handshake(self):
        fake = FakeSchool(device="nf")
        with self.assertRaises(school.InvalidCredentials):
            run(fake)
        self.assertFalse(any(call[0] == "POST" and call[1].startswith("https://one.ahu.edu.cn/cas/login") for call in fake.calls))

    def test_captcha_on_the_device_handshake(self):
        with self.assertRaises(school.VerificationRequired):
            run(FakeSchool(device="captcha"))

    def test_unknown_device_answer_is_a_protocol_change(self):
        with self.assertRaises(school.ProtocolChanged):
            run(FakeSchool(device="something-new"))

    def test_rejected_login_lands_back_on_the_login_page(self):
        with self.assertRaises(school.InvalidCredentials):
            run(FakeSchool(login="rejected"))

    def test_security_check_412(self):
        fake = FakeSchool(entry=412)
        with self.assertRaises(school.VerificationRequired):
            run(fake)
        self.assertEqual(len(fake.calls), 1)

    def test_redirect_outside_the_whitelist_is_never_followed(self):
        fake = FakeSchool(evil_redirect=True)
        with self.assertRaises(school.ProtocolChanged):
            run(fake)
        self.assertEqual(len(fake.calls), 1)

    def test_login_form_without_lt_is_a_protocol_change(self):
        with self.assertRaises(school.ProtocolChanged):
            run(FakeSchool(no_lt=True))

    def test_timetable_failure_and_garbage(self):
        with self.assertRaises(school.UpstreamUnavailable):
            run(FakeSchool(table=500))
        with self.assertRaises(school.ProtocolChanged):
            school.course_codes("{broken")

    def test_network_errors_become_upstream_unavailable(self):
        def down(request, timeout=None):
            raise urllib.error.URLError("connection refused")

        with self.assertRaises(school.UpstreamUnavailable):
            school.fetch_courses(ACCOUNT, SECRET, client=school.Client(down))


class CourseCodes(unittest.TestCase):
    def test_normalizes_dedupes_and_drops_slots_without_weeks(self):
        self.assertEqual(school.course_codes(json.dumps(PRINT_DATA)), EXPECTED)
        self.assertEqual(school.course_codes("[]"), {})
        self.assertEqual(school.normalize_code(" 202620271-zh35204.016 "), "ZH35204")
        self.assertEqual(school.normalize_code(None), "")


if __name__ == "__main__":
    unittest.main()
