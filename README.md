# AHUTong Exam Prediction (Web)

A small web service that tells Anhui University students when their final exams are likely to be held. It is the web counterpart of the exam-prediction feature in [AHUTong](https://openahu.org/projects/ahutong/), the unofficial campus app, made for students who cannot install the Android build.

Live: <https://ahutong.inchangejiang.cn/examprediction> · Privacy policy (Chinese): <https://ahutong.inchangejiang.cn/examprediction/privacy>

> Unofficial tool. Not affiliated with or endorsed by Anhui University, and not a replacement for the official student portal. Predictions are inferred from classroom bookings and may be incomplete; the official exam schedule always prevails.

## How it works

The service reads the course codes of your current timetable, then matches them against a daily summary of classroom bookings produced by a separate job — the same data the app uses. Course codes are matched exactly; there is no guessing by course name, so a missing prediction is preferred over a wrong one.

| Step | Detail |
| --- | --- |
| 1. Login | University account mode: the server submits the SSO login form on your behalf, only to read your course codes. |
| 2. Course codes | The server fetches the current semester and the timetable print data. The JSON mode parses the `get-data` response instead. |
| 3. Matching | Exact match on normalized course codes against the booking summary. A semester mismatch hides predictions. |

## Three ways to use it

| Mode | How it works | Who it is for |
| --- | --- | --- |
| University account | Enter your student ID and SSO password. The server logs in once, reads course codes, and discards everything. | Phones |
| Timetable JSON | Copy the course-table response from your own browser's dev tools and paste it. It is parsed locally and never uploaded. | Anyone who prefers not to share a password, or is on a computer |
| Guest search | No login at all. Search every published arrangement by course name or code. | Anyone who just wants the time of one course |

Both account-based modes produce the same course list and share the matching code (`app/match.js`).

## Privacy

Only course codes are kept. Everything else is discarded.

| Data | Path | Lifetime | Visible to |
| --- | --- | --- | --- |
| Student ID and password | Browser → server → university SSO, HTTPS throughout | Memory of one request | No one |
| Session cookies from the university | Server memory | Dropped when the request ends | No one |
| Raw timetable (name, class, teachers, rooms) | Server memory, only course codes and names are extracted | Discarded right after extraction | Never returned, never logged |
| Prediction results | Returned to the browser | Not cached | You |
| Service logs | Server disk | Rotated with deployments | Time, outcome and duration only |

- No database, no cookies of our own, no local storage, no analytics, no third-party scripts.
- Every visit starts with a consent dialog that must be explicitly confirmed; the choice is never stored.
- Credentials are sent only to `https://one.ahu.edu.cn/cas/`; every redirect is checked against a host allowlist.
- Abuse limits: 5 logins per IP per 10 minutes, 3 concurrent logins, a student ID pauses for 30 minutes after 3 failed attempts, and account login pauses for 10 minutes after 5 consecutive upstream failures.
- Automated tests assert that logs, API responses and outgoing requests contain no student ID or password (`tests/test_school.py`, `tests/test_service.py`).

The full policy is [PRIVACY.md](PRIVACY.md) (Chinese, mirrored on the live site). It is the source of truth; the served page is generated from it by `tools/build_privacy.py`, and a test fails if the two drift apart.

## Requirements

- Python 3.12, standard library only.
- Node 20+ only for `tests/test_match.js`.
- A reverse proxy that terminates TLS and forwards `X-Forwarded-For` (used for rate limiting).

## Running

```bash
python -m unittest discover -s tests -p "test_*.py"
node tests/test_match.js

python app/service.py --schedule-dir <directory holding exam_schedule.json> --port 8787
python tools/build_privacy.py          # regenerate app/privacy.html after editing PRIVACY.md
```

Endpoints:

| Path | Method | Purpose |
| --- | --- | --- |
| `/examprediction` | GET | Page |
| `/examprediction/privacy` | GET | Privacy policy page |
| `/examprediction/match.js` | GET | Matching script shared by both modes |
| `/examprediction/api/schedule` | GET | Booking summary, cached for 5 minutes |
| `/examprediction/api/courses` | POST | `{"username": "...", "password": "..."}` → current semester and course codes |
| `/healthz` | GET | Liveness |

## Deployment

```bash
SCHEDULE_DIR=/path/to/exam SOURCE_URL=https://github.com/you/repo docker compose up -d --build
```

| Variable | Meaning |
| --- | --- |
| `SCHEDULE_DIR` | Directory containing `exam_schedule.json`, mounted read-only (a directory, not a single file: the daily job replaces the file) |
| `SOURCE_URL` | Optional https URL of the public repository, shown in the page footer |
| `PROXY_NETWORK` | Docker network shared with the reverse proxy (default `deploy_default`) |

The container publishes no port; forward it from the reverse proxy. It runs as an unprivileged user on a read-only filesystem with all capabilities dropped. Timeouts, rate limits and breaker parameters are CLI flags (`--rate-limit`, `--rate-window`, `--max-inflight`, `--account-fails`, `--account-block`, `--pause-after`, `--pause-seconds`).

## Booking summary contract

`exam_schedule.json` is produced daily by a separate aggregation job:

```json
{
  "schema_version": 1,
  "semester": "2026-2027-1",
  "generated_at": "2026-12-10T03:36:14+08:00",
  "complete": false,
  "missing": ["2026-12-03:2"],
  "count": 543,
  "courses": [
    { "code": "YJ40101", "base_code": "YJ40101", "name": "应用微积分I", "date": "2026-12-05", "start": "10:20", "end": "12:20" }
  ]
}
```

Anything but `schema_version: 1` is not displayed. `complete: false` means some dates are missing, and the page says so.

## Layout

```
app/
  service.py   HTTP service: pages, public summary, login endpoint, limits, breaker
  school.py    SSO login and timetable reading
  semester.py  Extract the current semester from the timetable page
  cas_des.py   strEnc port used by the login form, standard library only
  index.html   Page
  match.js     Course parsing and matching, pure functions shared by both modes
  privacy.html Generated privacy page
tools/
  build_privacy.py   Render PRIVACY.md into app/privacy.html
tests/               Python unittest and Node tests
Dockerfile
compose.yml
```

## Known limitations

- Predictions carry a date and a time window only; no rooms or seats.
- Coverage is limited to what the academic system has published; `complete: false` flags gaps.
- When the university demands browser verification or a captcha, account mode is unavailable and the page says so.
- The university systems can change at any time; the parsers then need updating.
- The interface is in Chinese.

## Third-party notice

`app/cas_des.py` is a Python port of `strEnc` from the university's public login script `des.js`; test vectors live in `tests/vectors.jsonl`. The school names and marks mentioned here identify the data source only.

## License

GPL-3.0-only, see [LICENSE](LICENSE). Copyright (C) 2026 InChange-Jiang.

[简体中文](README.zh-CN.md)
