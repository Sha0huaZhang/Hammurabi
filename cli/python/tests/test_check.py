"""check.py 的测试。非规范。

运行：python3 cli/python/tests/test_check.py
"""

import os
import sys
import unittest

_here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _here)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "hammc"))

import i18n  # noqa: E402

i18n.set_lang("zh")   # 断言的是中文文案

from check import lint  # noqa: E402
from render import render  # noqa: E402  —— 直接测随包发布的渲染器

H = "%!HAM 0.2\n"


def run(body: str) -> list[tuple[int, str]]:
    return lint((H + body).encode())


class CleanTest(unittest.TestCase):
    def test_valid_document(self):
        self.assertEqual(run("\n# 标题\n\n正文\n"), [])

    def test_all_examples_clean(self):
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "..", "..", "..", "examples")
        for name in sorted(os.listdir(root)):
            if name.endswith((".ham", ".hammu")):
                with open(os.path.join(root, name), "rb") as f:
                    self.assertEqual(lint(f.read()), [], name)

    def test_readme_ham_clean(self):
        # 仓库根目录的 README.ham 是本格式的自述文件，改了规则就会牵动它。
        # 发布包里没有这个文件（只有 README.txt），所以缺席时跳过——
        # 否则 `hamc --test` 会在包内跑挂，release.sh 的冒烟就红了。
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "..", "..", "..")
        path = os.path.join(root, "README.ham")
        if not os.path.exists(path):
            self.skipTest("不在仓库里（发布包只带 README.txt）")
        with open(path, "rb") as f:
            data = f.read()
        self.assertEqual(lint(data), [], "README.ham")
        html = render(data)
        self.assertEqual(html.count("<h1"), 1, "README.ham 应只有一个标题")
        self.assertIn("<table", html, "README.ham 应含表格")


class PositionTest(unittest.TestCase):
    def test_block_line(self):
        got = run("\n# 标题\n\n::: Whatever\n:::\n")
        self.assertEqual(got[0][0], 5)          # 文件第 5 行

    def test_inline_line(self):
        got = run("\n![a](b){width=0%}\n")
        self.assertEqual(got[0][0], 3)

    def test_line_inside_quote(self):
        got = run("\n> 引用\n> \n> ::: Nope\n")
        self.assertEqual(got[0][0], 5)          # 引用内部的具体行

    def test_shebang_offset(self):
        raw = "#!/usr/bin/env hamc\n%!HAM 0.2\n\n::: Nope\n:::\n".encode()
        self.assertEqual(lint(raw)[0][0], 4)


class HeaderTest(unittest.TestCase):
    def test_not_a_ham_file(self):
        got = lint("hello\n".encode())
        self.assertEqual(got[0][0], 0)
        self.assertIn("不是 .ham 文件", got[0][1])

    def test_unsupported_version(self):
        got = lint("%!HAM 9.0\n\n正文\n".encode())
        self.assertIn("不支持的格式版本", got[0][1])


class TwinCharTest(unittest.TestCase):
    """全角字符冒充半角语法字符。只报"结构位置"的笔误，中文全角标点不管。"""

    def test_fullwidth_bang_before_bracket(self):
        got = run("\n！[图](a.png)\n")
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0].line, 3)
        self.assertIn("U+FF01", got[0].message)

    def test_fullwidth_hash_at_line_start(self):
        self.assertIn("U+FF03", run("\n＃ 标题\n")[0].message)

    def test_fullwidth_quote(self):
        self.assertIn("U+FF1E", run("\n＞ 引用\n")[0].message)

    def test_fullwidth_brackets_before_paren(self):
        got = run("\n［注］（见上）\n")
        self.assertEqual(len(got), 1)
        self.assertIn("U+FF3B", got[0].message)

    def test_fullwidth_percent_in_width(self):
        got = run("\n![a](b.png){width=50％}\n")
        self.assertTrue(any("U+0025" in p.message for p in got))

    def test_ordinary_chinese_punctuation_is_fine(self):
        # 全角标点在中文正文里是正确写法，一条都不能报
        for body in ("\n正常中文！很好。\n", "\n他说：「走吧？」\n",
                     "\n（见上文）\n", "\n价格 50％\n"):
            with self.subTest(body=body):
                self.assertEqual(run(body), [], body)

    def test_bracket_without_following_paren_is_fine(self):
        self.assertEqual(run("\n［注］见上\n"), [])

    def test_code_block_is_literal(self):
        self.assertEqual(run("\n```text\n！[x](y)\n```\n"), [])

    def test_english_message(self):
        i18n.set_lang("en")
        try:
            got = run("\n！[图](a.png)\n")
            self.assertIn("possible typo", got[0].message)
        finally:
            i18n.set_lang("zh")


class ReuseTest(unittest.TestCase):
    def test_check_agrees_with_render(self):
        # 检查通过 ⇔ 渲染不报错。这是检查器存在的意义。
        # 用 render 直接测：发布包里就是这个模块，
        # 而且"检查器与渲染器一致"本来就该拿真正的渲染器来验。
        cases = ["\n# 标题\n", "\n::: Whatever\n:::\n", "\n![a](/x)\n",
                 "\n::: Rule\nx\n:::\n", "\n| a |\n| - |\n",
                 # 标题带属性链：曾出现 check 说通过、render 抛 AttributeError
                 "\n## ^Right 附录\n", "\n## ^Center^Indent=2 居中且缩进\n"]
        for body in cases:
            raw = (H + body).encode()
            checked = lint(raw)
            try:
                render(raw)
                rendered_ok = True
            except Exception:
                rendered_ok = False
            self.assertEqual(not checked, rendered_ok, body)


if __name__ == "__main__":
    unittest.main(verbosity=2)
