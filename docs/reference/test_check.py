"""docs/reference/check.py 的测试。非规范。

运行：python3 docs/reference/test_check.py
"""

import os
import sys
import unittest

_here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _here)
sys.path.insert(0, os.path.join(_here, "..", "..", "tools"))

import i18n  # noqa: E402

i18n.set_lang("zh")   # 断言的是中文文案

from check import lint  # noqa: E402

H = "%!HAM 1.0\n"


def run(body: str) -> list[tuple[int, str]]:
    return lint((H + body).encode())


class CleanTest(unittest.TestCase):
    def test_valid_document(self):
        self.assertEqual(run("\n# 标题\n\n正文\n"), [])

    def test_all_examples_clean(self):
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "..", "..", "examples")
        for name in sorted(os.listdir(root)):
            if name.endswith((".ham", ".hammu")):
                with open(os.path.join(root, name), "rb") as f:
                    self.assertEqual(lint(f.read()), [], name)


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
        raw = "#!/usr/bin/env hamc\n%!HAM 1.0\n\n::: Nope\n:::\n".encode()
        self.assertEqual(lint(raw)[0][0], 4)


class HeaderTest(unittest.TestCase):
    def test_not_a_ham_file(self):
        got = lint("hello\n".encode())
        self.assertEqual(got[0][0], 0)
        self.assertIn("不是 .ham 文件", got[0][1])

    def test_unsupported_version(self):
        got = lint("%!HAM 9.0\n\n正文\n".encode())
        self.assertIn("不支持的格式版本", got[0][1])


class ReuseTest(unittest.TestCase):
    def test_check_agrees_with_render(self):
        # 检查通过 ⇔ 渲染不报错。这是检查器存在的意义。
        import preview
        cases = ["\n# 标题\n", "\n::: Whatever\n:::\n", "\n![a](/x)\n",
                 "\n::: Rule\nx\n:::\n", "\n| a |\n| - |\n"]
        for body in cases:
            raw = (H + body).encode()
            checked = lint(raw)
            try:
                preview.render(raw)
                rendered_ok = True
            except Exception:
                rendered_ok = False
            self.assertEqual(not checked, rendered_ok, body)


if __name__ == "__main__":
    unittest.main(verbosity=2)
