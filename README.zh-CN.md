# 安大通 考试预测（网页版）

给不方便安装安卓客户端的同学用的网页入口：读取本学期课表的课程号，用课程号去查公开的考试安排汇总数据，给出每门课的预测考试时间。

线上地址：<https://ahutong.inchangejiang.cn/examprediction>　开源仓库：<https://github.com/InChange-Jiang/AHUTong-WebExamPrediction>

[English](README.md)

非官方页面，只做「预测」，不替代智慧安大。预测数据来源于教务已公开的考试类教室占用情况，使用课表内各课程的课程号进行匹配。请以教务最终公布的排考情况为准。

## 三种使用方式

| 方式 | 做法 | 适合谁 |
|---|---|---|
| 智慧安大登录 | 输入学号和统一认证密码，由服务端代为登录并读取课程号 | 手机上直接用 |
| 课表JSON登录 | 自己在电脑浏览器里取出课表接口的返回内容，粘贴进页面 | 不想把密码交给本站的人 |
| 访客登录 | 不涉及任何登录信息，在访客弹窗里按课程名或课程号检索全部已公开的考试安排 | 只想查某门课考试时间的人 |

两种方式得到同一份课程清单，匹配用的是同一份代码（`app/match.js`）。课表数据只在浏览器里解析，不上传。

每次打开页面都需要勾选确认《隐私政策》后才能查询，点击「不同意」则无法使用。确认状态不做保存，刷新页面或再次访问时需要重新确认。

## 隐私

隐私政策原文是 [PRIVACY.md](PRIVACY.md)，线上页面在 <https://ahutong.inchangejiang.cn/examprediction/privacy>，由 `tools/build_privacy.py` 从原文生成。改政策只改 Markdown，然后重新生成页面，测试会检查两者是否一致。页面页脚同时提供隐私政策与本开源仓库的链接。

核心原则：只取课程号，其余一律不留。

| 数据 | 经过哪里 | 留多久 | 谁能看到 |
|---|---|---|---|
| 学号和密码 | 浏览器到服务，服务到统一认证，全程 HTTPS | 仅本次请求的内存 | 没有人 |
| 学校的会话 Cookie | 仅服务内存 | 请求结束即丢弃 | 没有人 |
| 课表原始数据（含姓名、班级、教师等） | 仅服务内存，只提取课程号和课程名 | 解析完即丢弃 | 不返回页面，不进日志 |
| 预测结果 | 返回浏览器 | 不缓存 | 学生本人 |
| 服务日志 | 服务器磁盘 | 随部署轮换 | 只有时间、结果类别、耗时 |

- 密码不写日志、不落盘、不进数据库、不进命令行参数，报错信息里也不带。
- 密码只发往 `https://one.ahu.edu.cn/cas/`，每一跳跳转都先校验主机白名单。
- 服务不种 Cookie，不写本地存储。页面不加载任何第三方脚本，样式和脚本都由本站提供。
- 没有数据库，容器没有持久化存储。服务器上落盘的只有公开的预测数据。

如何自行核对：

1. 通读 `app/` 目录，运行时一共四个 Python 文件加一个页面和一个匹配脚本。
2. 跑 `python -m unittest discover -s tests -p "test_*.py"`，其中 `test_logs_hold_nothing_personal`、`test_success_returns_course_codes_only` 和 `test_school.py` 里的用例分别验证日志、响应和发往学校的请求里不出现学号和密码。

## 工作原理

1. 登录（仅智慧安大登录）：进教务入口，跳到统一认证，取登录表单里的 `lt`，计算 `rsa`，做设备握手，提交表单，回到教务。
2. 读取课程号：在课表页取到当前学期，请求 `print-data`，课程号归一化，丢掉没有排课周的条目。课表JSON登录解析的是 `get-data` 返回里的 `lessons`，规则相同。
3. 匹配：只用课程号精确匹配预测数据里的 `code` 或 `base_code`，不做课程名兜底。按「课程加日期」合并，同一门课同一天有多个起始时间显示为「最早时间起多批次」。课表学期与预测数据的学期不一致时不展示。

## 目录

```
app/
  service.py   HTTP 服务：页面、公开的预测数据、读取课程号的接口；限流、账号锁定、并发上限、熔断
  school.py    统一认证登录与课表读取
  semester.py  从课表页读当前学期
  cas_des.py   登录表单 rsa 字段的 strEnc 移植，仅标准库
  index.html   页面
  match.js     课程清单解析与预测匹配，纯函数，两种方式共用
  privacy.html 隐私政策页面，由 PRIVACY.md 生成
tools/
  build_privacy.py  把 PRIVACY.md 渲染成 app/privacy.html
tests/         单元测试（Python unittest 与 Node）
Dockerfile
compose.yml
LICENSE        GPL-3.0 许可证全文
```

## 运行与测试

```
python -m unittest discover -s tests -p "test_*.py"
node tests/test_match.js

python tools/build_privacy.py     # 改完 PRIVACY.md 后重新生成隐私政策页面
python app/service.py --schedule-dir <存放 exam_schedule.json 的目录> --port 8787
```

## 部署

```
SCHEDULE_DIR=/path/to/exam SOURCE_URL=https://github.com/you/repo docker compose up -d --build
```

- 容器不对外发布端口，由反向代理转发到 8787，并需要传入 `X-Forwarded-For` 用于限流。
- `SCHEDULE_DIR` 指向存放 `exam_schedule.json` 的目录，以只读方式挂载。挂目录而不是单个文件，因为汇总任务会用新文件替换旧文件。
- `SOURCE_URL` 可选，填公开仓库的 https 地址，页面页脚会出现「开源仓库」链接。

## 预测数据契约

`exam_schedule.json` 由每日汇总任务生成：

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

`schema_version` 不是 1 时页面不展示预测。

## 保护机制

按 IP 限流，同一学号连续失败后暂时不再接受该学号的查询，全局并发上限，上游连续异常时自动暂停一段时间。默认值和启动参数见 `app/service.py`。

## 已知限制

- 预测只有日期和时段，没有考场和座位。
- 汇总数据未抓全（`complete` 为 `false`）时可能漏报，页面会提示。
- 教务返回 412 要求安全验证，或多次失败后出现验证码时，智慧安大登录无法使用，页面会提示稍后再试。
- 教务或统一认证改版后需要同步调整解析。

## 第三方说明

`app/cas_des.py` 是学校统一认证公开脚本 `des.js` 中 `strEnc` 的 Python 移植，测试向量在 `tests/vectors.jsonl`。

## 许可证

GPL-3.0-only，全文见 [LICENSE](LICENSE)。版权所有 (C) 2026 InChange-Jiang。
