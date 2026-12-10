"""School side of the lookup: CAS login and the course codes of the student's timetable.

One Client (one cookie jar) per login and nothing is written anywhere. Credentials are only
ever POSTed to https://one.ahu.edu.cn/cas/, and every redirect hop is checked against a host
whitelist before it is followed.
"""
import http.cookiejar
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

from cas_des import str_enc
from semester import extract_semester

JW = "https://jw.ahu.edu.cn"
CAS = "https://one.ahu.edu.cn"
ALLOWED_HOSTS = ("jw.ahu.edu.cn", "one.ahu.edu.cn")
USER_AGENT = (
    "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Mobile Safari/537.36"
)
REDIRECTS = (301, 302, 303, 307, 308)
MAX_HOPS = 12
COURSE_TABLE = JW + "/student/for-std/course-table"
HOME = "jw.ahu.edu.cn/student/home"


class SchoolError(Exception):
    """`code` is what the API reports; the detail never contains anything the user typed."""

    code = "UPSTREAM_UNAVAILABLE"
    status = 503


class InvalidCredentials(SchoolError):
    code = "INVALID_CREDENTIALS"
    status = 400


class VerificationRequired(SchoolError):
    code = "VERIFICATION_REQUIRED"


class ProtocolChanged(SchoolError):
    code = "PROTOCOL_CHANGED"


class UpstreamUnavailable(SchoolError):
    code = "UPSTREAM_UNAVAILABLE"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _text(body):
    return body.decode("utf-8", "replace") if isinstance(body, bytes) else (body or "")


def _where(url):
    parts = urllib.parse.urlsplit(url)
    return "%s%s" % (parts.hostname, parts.path)


def _safe(url):
    parts = urllib.parse.urlsplit(url)
    return parts.scheme == "https" and parts.hostname in ALLOWED_HOSTS


class LoginForm(HTMLParser):
    def __init__(self):
        super().__init__()
        self.inside = False
        self.action = ""
        self.fields = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "form" and attrs.get("id") == "loginForm":
            self.inside = True
            self.action = attrs.get("action") or ""
        elif tag == "input" and self.inside and attrs.get("name"):
            self.fields[attrs["name"]] = attrs.get("value") or ""

    def handle_endtag(self, tag):
        if tag == "form":
            self.inside = False


def normalize_code(value):
    code = str(value or "").strip().upper()
    found = re.search(r"[A-Z]{2}\d{5}(?:-\d+)?", code)
    return found.group(0) if found else code


def course_codes(print_data):
    """{normalized course code: course name}; slots without teaching weeks are dropped, as in the app."""
    try:
        table = json.loads(print_data)
    except ValueError:
        raise ProtocolChanged("timetable") from None
    activities = []
    if isinstance(table, dict) and isinstance(table.get("studentTableVms"), list) and table["studentTableVms"]:
        activities = table["studentTableVms"][0].get("activities") or []
    courses = {}
    for activity in activities:
        if not isinstance(activity, dict) or not activity.get("weekIndexes"):
            continue
        code = str(activity.get("courseCode") or "").strip() or str(activity.get("lessonCode") or "").strip()
        key = normalize_code(code)
        if key and key not in courses:
            courses[key] = str(activity.get("courseName") or "")
    return courses


class Client:
    """A cookie jar plus an opener that never follows redirects on its own."""

    def __init__(self, opener=None):
        jar = http.cookiejar.CookieJar()
        director = urllib.request.OpenerDirector()
        # The cookie processor has to run before the error processor, otherwise cookies set on
        # a redirect response are dropped; build_opener() would add it last.
        for handler in (
            urllib.request.HTTPCookieProcessor(jar),
            urllib.request.HTTPSHandler(),
            urllib.request.HTTPHandler(),
            _NoRedirect(),
            urllib.request.HTTPDefaultErrorHandler(),
            urllib.request.HTTPErrorProcessor(),
        ):
            director.add_handler(handler)
        self.open = opener or director.open

    def request(self, url, data=None, referer=None):
        headers = {"User-Agent": USER_AGENT}
        if data is not None:
            data = urllib.parse.urlencode(data).encode("ascii")
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        if referer:
            headers["Referer"] = referer
        request = urllib.request.Request(url, data=data, headers=headers)
        try:
            with self.open(request, timeout=25) as response:
                return response.status, response.geturl(), response.read(), response.headers
        except urllib.error.HTTPError as error:
            return error.code, url, error.read(), error.headers

    def follow(self, url, data=None, referer=None):
        status, final, body, headers = self.request(url, data, referer)
        for _ in range(MAX_HOPS):
            if status not in REDIRECTS:
                break
            target = urllib.parse.urljoin(final, headers.get("Location", ""))
            if not _safe(target):
                raise ProtocolChanged("redirect")
            status, final, body, headers = self.request(target)
        else:
            raise ProtocolChanged("redirect loop")
        return status, final, body


def _device_info(status, body):
    if status != 200:
        return "http%d" % status
    try:
        return str(json.loads(_text(body)).get("info"))
    except (ValueError, AttributeError):
        return "non-json"


def _fetch(account, secret, client):
    status, cas_url, body = client.follow(JW + "/student/sso/login")
    if status == 412:
        raise VerificationRequired()
    if status != 200:
        raise UpstreamUnavailable("entry %d" % status)
    form = LoginForm()
    form.feed(_text(body))
    ticket = form.fields.get("lt", "")
    if not ticket or not form.action:
        raise ProtocolChanged("login form")

    lengths = {"ul": str(len(account)), "pl": str(len(secret)), "rsa": str_enc(account + secret + ticket, "1", "2", "3")}

    status, _, body = client.follow(CAS + "/cas/device", dict(lengths, method="login"))
    info = _device_info(status, body)
    if info == "unbind":
        status, _, body = client.follow(CAS + "/cas/device", {"saveDevice": "0", "method": "bind2"})
        info = _device_info(status, body)
    if info in ("nf", "err"):
        raise InvalidCredentials()
    if info != "ok":
        raise VerificationRequired() if ("captcha" in info or "verify" in info) else ProtocolChanged("device")

    action = urllib.parse.urljoin(cas_url, form.action)
    parts = urllib.parse.urlsplit(action)
    if parts.scheme != "https" or parts.hostname != "one.ahu.edu.cn" or not parts.path.startswith("/cas/"):
        raise ProtocolChanged("login action")
    fields = dict(lengths, lt=ticket, execution=form.fields.get("execution") or "e1s1", _eventId="submit")
    status, final, body = client.follow(action, fields)
    if not _where(final).startswith(HOME):
        status, final, body = client.follow(JW + "/student/sso/login")
    if not _where(final).startswith(HOME):
        raise InvalidCredentials()

    status, _, body = client.follow(COURSE_TABLE)
    semester = extract_semester(_text(body)) if status == 200 else None
    if not semester or not semester.get("id"):
        raise ProtocolChanged("semester")
    term = int(semester["id"])
    status, _, body = client.follow(
        COURSE_TABLE + "/semester/%d/print-data?semesterId=%d&hasExperiment=false" % (term, term),
        referer=COURSE_TABLE,
    )
    if status != 200:
        raise UpstreamUnavailable("timetable %d" % status)
    return str(semester.get("name") or ""), course_codes(_text(body))


def fetch_courses(account, secret, client=None):
    """(semester name, {normalized course code: course name}) of the student's current timetable."""
    account, secret = account.strip(), secret.strip()
    try:
        return _fetch(account, secret, client or Client())
    except SchoolError:
        raise
    except (urllib.error.URLError, OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as error:
        raise UpstreamUnavailable(type(error).__name__) from None
