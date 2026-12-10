#!/usr/bin/env python3
"""Render PRIVACY.md into app/privacy.html with the page's own styling.

Standard library only, and only the Markdown constructs the policy actually uses: headings,
paragraphs, block quotes, ordered and bullet lists, pipe tables, fenced code, **bold** and bare
URLs. Run after editing PRIVACY.md; tests/test_privacy.py fails when the committed page is out
of date.

Usage: python tools/build_privacy.py
"""
import html
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = os.path.join(ROOT, "PRIVACY.md")
TARGET = os.path.join(ROOT, "app", "privacy.html")

ORDERED = re.compile(r"^(\d+)\.\s+(.*)$")
BULLET = re.compile(r"^-\s+(.*)$")
ROW = re.compile(r"^\|(.*)\|\s*$")
SEPARATOR = re.compile(r"^\|(\s*:?-+:?\s*\|)+\s*$")

CSS = """
:root {
  --bg: #ffffff; --bg-2: #f7f7f6; --ink: #24252c; --ink-2: #55565e; --ink-3: #7f7f7f; --line: #e6e6e4;
  --sans: "PingFang SC", "MiSans", "Noto Sans SC", "HarmonyOS Sans SC", "Microsoft YaHei",
    -apple-system, BlinkMacSystemFont, sans-serif;
}
@media (prefers-color-scheme: dark) {
  :root { --bg: #0b0b0c; --bg-2: #141415; --ink: #f2f2f2; --ink-2: #b4b4b8; --ink-3: #8a8a8a; --line: #282828; }
}
*, *::before, *::after { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--ink);
  font-family: var(--sans);
  font-size: 16px;
  line-height: 1.8;
  -webkit-font-smoothing: antialiased;
}
.wrap { max-width: 820px; margin: 0 auto; padding: 56px 24px 80px; }
.back { display: inline-block; margin-bottom: 40px; font-size: 12px; letter-spacing: .1em; color: var(--ink-3); text-decoration: none; }
.back:hover { color: var(--ink); }
h1 { margin: 0 0 24px; font-size: clamp(26px, 4.4vw, 40px); line-height: 1.3; letter-spacing: .02em; }
h2 { margin: 56px 0 20px; padding-top: 28px; border-top: 1px solid var(--ink); font-size: 20px; line-height: 1.4; letter-spacing: .03em; }
h3 { margin: 32px 0 12px; font-size: 16px; letter-spacing: .03em; }
p { margin: 0 0 14px; font-size: 15px; line-height: 1.9; color: var(--ink-2); }
strong { color: var(--ink); font-weight: 600; }
a { color: var(--ink); text-decoration: underline; text-underline-offset: 3px; overflow-wrap: anywhere; }
blockquote { margin: 0 0 24px; padding: 20px 24px; border-left: 2px solid var(--ink); background: var(--bg-2); }
blockquote p:last-child { margin-bottom: 0; }
ol, ul { margin: 0 0 16px; padding-left: 1.6em; }
li { margin-bottom: 8px; font-size: 15px; line-height: 1.9; color: var(--ink-2); }
li::marker { color: var(--ink-3); }
.table-wrap { margin: 20px 0 28px; overflow-x: auto; }
table { width: 100%; border-collapse: collapse; font-size: 13px; line-height: 1.7; }
th, td { padding: 10px 12px; border: 1px solid var(--line); text-align: left; vertical-align: top; color: var(--ink-2); }
th { font-weight: 600; color: var(--ink); background: var(--bg-2); white-space: nowrap; }
pre {
  margin: 16px 0 20px; padding: 16px; overflow-x: auto; border: 1px solid var(--line);
  font: 12px/1.6 ui-monospace, SFMono-Regular, Consolas, "Liberation Mono", monospace; color: var(--ink-2);
}
.foot {
  display: flex; flex-wrap: wrap; justify-content: center; gap: 4px 16px; padding: 0 24px 28px;
  font-size: 11px; color: var(--ink-3); text-align: center;
}
.foot a { color: inherit; text-decoration: none; }
"""

PAGE = (
    '<!doctype html>\n<html lang="zh-CN">\n<head>\n<meta charset="utf-8">\n'
    '<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>%s</title>\n'
    '<link rel="icon" type="image/png" href="/examprediction/logo-light.png">\n'
    '<meta name="referrer" content="no-referrer">\n<style>%s</style>\n</head>\n<body>\n'
    '<main class="wrap">\n<a class="back" href="/examprediction">返回考试预测</a>\n%s\n</main>\n'
    '<footer class="foot">\n'
    '  <a href="https://beian.miit.gov.cn/" target="_blank" rel="noopener">皖ICP备2026036443号</a>\n'
    '  <a href="https://beian.mps.gov.cn/#/query/webSearch?code=34019102001599" target="_blank" rel="noopener">皖公网安备34019102001599号</a>\n'
    '</footer>\n</body>\n</html>\n'
)


def inline(text):
    """Escaped text with **bold** and bare URLs turned into links."""
    text = html.escape(text, quote=False)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(https?://[^\s<>）」,。；]+)", r'<a href="\1" rel="noopener">\1</a>', text)
    return text


def cells(row):
    return [cell.strip() for cell in row.strip().strip("|").split("|")]


def convert(markdown):
    """The policy's Markdown subset, block by block."""
    lines = markdown.split("\n")
    blocks = []
    paragraph = []
    items = []
    list_tag = ""
    index = 0

    def flush():
        nonlocal items, list_tag
        if paragraph:
            blocks.append("<p>" + "<br>".join(inline(line) for line in paragraph) + "</p>")
            paragraph.clear()
        if items:
            blocks.append("<%s>%s</%s>" % (list_tag, "".join("<li>%s</li>" % item for item in items), list_tag))
            items, list_tag = [], ""

    while index < len(lines):
        line = lines[index]
        stripped = line.strip()
        if stripped.startswith("```"):
            flush()
            code = []
            index += 1
            while index < len(lines) and not lines[index].strip().startswith("```"):
                code.append(lines[index])
                index += 1
            blocks.append("<pre>" + html.escape("\n".join(code), quote=False) + "</pre>")
        elif line.startswith("### "):
            flush()
            blocks.append("<h3>" + inline(line[4:].strip()) + "</h3>")
        elif line.startswith("## "):
            flush()
            blocks.append("<h2>" + inline(line[3:].strip()) + "</h2>")
        elif line.startswith("# "):
            flush()
            blocks.append("<h1>" + inline(line[2:].strip()) + "</h1>")
        elif stripped.startswith(">"):
            flush()
            quoted = []
            while index < len(lines) and lines[index].strip().startswith(">"):
                text = lines[index].strip()[1:].strip()
                if text:
                    quoted.append("<p>" + inline(text) + "</p>")
                index += 1
            blocks.append("<blockquote>" + "".join(quoted) + "</blockquote>")
            continue
        elif ROW.match(line) and index + 1 < len(lines) and SEPARATOR.match(lines[index + 1]):
            flush()
            header = cells(line)
            index += 2
            rows = []
            while index < len(lines) and lines[index].strip() and ROW.match(lines[index]):
                rows.append(cells(lines[index]))
                index += 1
            head = "".join("<th>%s</th>" % inline(cell) for cell in header)
            body = "".join(
                "<tr>%s</tr>" % "".join("<td>%s</td>" % inline(cell) for cell in row) for row in rows)
            blocks.append('<div class="table-wrap"><table><thead><tr>%s</tr></thead><tbody>%s</tbody>'
                          "</table></div>" % (head, body))
            continue
        else:
            ordered, bullet = ORDERED.match(stripped), BULLET.match(stripped)
            if ordered or bullet:
                if paragraph:
                    flush()
                tag, item = ("ol", ordered.group(2)) if ordered else ("ul", bullet.group(1))
                if items and list_tag != tag:
                    flush()
                list_tag = tag
                items.append(inline(item))
            elif not stripped:
                flush()
            else:
                if items:
                    flush()
                paragraph.append(stripped)
        index += 1
    flush()
    return "\n".join(blocks)


def render(markdown):
    title = next((line[2:].strip() for line in markdown.split("\n") if line.startswith("# ")), "隐私政策")
    return PAGE % (html.escape(title, quote=True), CSS, convert(markdown))


def main():
    with open(SOURCE, encoding="utf-8") as handle:
        markdown = handle.read()
    page = render(markdown)
    with open(TARGET, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(page)
    pending = [number for number, line in enumerate(markdown.split("\n"), 1) if "【" in line]
    print("wrote %s (%d chars); lines still holding a placeholder: %s" % (
        os.path.relpath(TARGET, ROOT), len(page), pending or "none"))


if __name__ == "__main__":
    main()
