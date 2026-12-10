"""PRIVACY.md is the source of truth; app/privacy.html must be exactly what it renders to."""
import importlib.util
import os
import unittest

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
SPEC = importlib.util.spec_from_file_location("build_privacy", os.path.join(ROOT, "tools", "build_privacy.py"))
build = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(build)


class Rendering(unittest.TestCase):
    def test_committed_page_is_the_current_markdown(self):
        with open(build.SOURCE, encoding="utf-8") as handle:
            markdown = handle.read()
        with open(build.TARGET, encoding="utf-8", newline="") as handle:
            committed = handle.read()
        self.assertEqual(committed, build.render(markdown))
        self.assertNotIn("\r", committed)

    def test_constructs(self):
        page = build.convert(
            "标题下的第一行\n第二行\n\n**粗体** 与 https://example.cn/a 结束\n\n1. 第一 <项>\n2. 第二\n\n"
            "- 甲\n- 乙\n\n> **提示**\n\n| 列一 | 列二 |\n| --- | --- |\n| a | b |\n\n```\n<a>-->\n```")
        self.assertIn("<p>标题下的第一行<br>第二行</p>", page)
        self.assertIn('<p><strong>粗体</strong> 与 <a href="https://example.cn/a" rel="noopener">'
                      "https://example.cn/a</a> 结束</p>", page)
        self.assertIn("<ol><li>第一 &lt;项&gt;</li><li>第二</li></ol>", page)
        self.assertIn("<ul><li>甲</li><li>乙</li></ul>", page)
        self.assertIn("<blockquote><p><strong>提示</strong></p></blockquote>", page)
        self.assertIn("<th>列一</th><th>列二</th>", page)
        self.assertIn("<tr><td>a</td><td>b</td></tr>", page)
        self.assertIn("<pre>&lt;a&gt;--&gt;</pre>", page)

    def test_policy_names_the_public_repository_and_has_no_placeholders(self):
        with open(build.TARGET, encoding="utf-8") as handle:
            page = handle.read()
        # 两处提及，每处渲染成 href 与可见文本，共四次。
        self.assertEqual(page.count("https://github.com/InChange-Jiang/AHUTong-WebExamPrediction"), 4)
        self.assertNotIn("【", page)

    def test_page_states_the_current_consent_flow(self):
        with open(build.TARGET, encoding="utf-8") as handle:
            page = handle.read()
        for needle in ("我已阅读并同意", "同意并继续", "每次打开本页面", "不会记录或保存你的确认状态"):
            self.assertIn(needle, page)
        self.assertNotIn("点击「查询」时，即表示", page)


if __name__ == "__main__":
    unittest.main()
