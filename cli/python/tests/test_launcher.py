"""`launcher.py` 与 `check.py` 的 `.hl` 分支的测试。非规范。

运行：python3 cli/python/tests/test_launcher.py
"""

import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

_here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _here)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "hammc"))

import i18n  # noqa: E402

i18n.set_lang("zh")   # 断言的是中文文案

import check  # noqa: E402
import launcher  # noqa: E402
from sniff import LauncherNotRenderable, UnsupportedVersionError, sniff  # noqa: E402

HL = "%!HL 1.0\n"
SHEBANG = "#!/usr/bin/env hamc\n"


def run_text(body: str, header: str = HL) -> tuple[int, str, str]:
    """把 `header + 空行 + body` 写成临时 .hl 再执行，返回 (退出码, stdout, stderr)。"""
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "t.hl")
        with open(path, "w", encoding="utf-8") as f:
            f.write(header + "\n" + body)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = launcher.run(path)
        return code, out.getvalue(), err.getvalue()


class HeaderTest(unittest.TestCase):
    def test_library_dir_has_ham(self):
        d = launcher.library_dir()
        self.assertIsNotNone(d)
        self.assertTrue(os.path.isfile(os.path.join(d, "ham.py")))

    def test_pad_keeps_line_numbers(self):
        self.assertEqual(launcher.pad("a\nb", 2), "\n\na\nb")

    def test_header_lines_counts_file_lines(self):
        raw = (SHEBANG + HL + "\nx\n").encode()
        self.assertEqual(launcher.header_lines(raw, sniff(raw)), 2)

    def test_refuses_ham_file(self):
        with self.assertRaises(launcher.LauncherError):
            launcher.run("x.hl", raw=b"%!HAM 1.0\n\nbody\n")

    def test_refuses_unsupported_generation(self):
        with self.assertRaises(UnsupportedVersionError):
            launcher.run("x.hl", raw=b"%!HL 2.0\n\nx = 1\n")


class RunTest(unittest.TestCase):
    def test_implicit_ham_preamble(self):
        code, out, _ = run_text(
            'say("hi")\n'
            'require_tool("python3")\n'
            'say(LAUNCHER_VERSION)\n')
        self.assertEqual(code, 0)
        self.assertEqual(out, "hi\n1.0\n")

    def test_system_exit_code(self):
        code, _, _ = run_text("import sys\nsys.exit(7)\n")
        self.assertEqual(code, 7)

    def test_exception_exits_one_and_points_at_hl(self):
        code, _, err = run_text('say("a")\n1 / 0\n')
        self.assertEqual(code, 1)
        self.assertIn("ZeroDivisionError", err)
        self.assertIn("t.hl\", line 4", err)      # 文件行号，含头部两行
        self.assertNotIn("launcher.py", err)      # hamc 自身的栈帧必须隐藏

    def test_syntax_error_reports_file_line(self):
        # 语法错误在启动前就失败，所以是 LauncherError 而不是脚本的退出码
        with self.assertRaises(launcher.LauncherError) as ctx:
            run_text("def broken(:\n")
        self.assertIn("第 3 行", str(ctx.exception))
        self.assertIn("Python 语法错误", str(ctx.exception))

    def test_script_dir_on_path(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "sibling.py"), "w", encoding="utf-8") as f:
                f.write("VALUE = 42\n")
            path = os.path.join(d, "t.hl")
            with open(path, "w", encoding="utf-8") as f:
                f.write(HL + "\nimport sibling\nsay(sibling.VALUE)\n")
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(launcher.run(path), 0)
            self.assertEqual(out.getvalue(), "42\n")


class CheckTest(unittest.TestCase):
    def test_valid_launcher_passes(self):
        self.assertEqual(check.lint((SHEBANG + HL + '\nsay("hi")\n').encode()), [])

    def test_syntax_error_is_reported(self):
        got = check.lint((HL + "\ndef broken(:\n").encode())
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0].line, 3)
        self.assertIn("Python 语法错误", got[0].message)

    def test_does_not_execute(self):
        # 副作用会留下痕迹。check MUST NOT 触发它。
        with tempfile.TemporaryDirectory() as d:
            marker = os.path.join(d, "ran")
            raw = (HL + "\nopen(%r, 'w').close()\n" % marker).encode()
            self.assertEqual(check.lint(raw), [])
            self.assertFalse(os.path.exists(marker))

    def test_unsupported_version_exit_code(self):
        got = check.lint(b"%!HL 2.0\n\nx = 1\n")
        self.assertEqual(got[0].exit_code, 3)

    def test_render_is_refused(self):
        import render
        with self.assertRaises(LauncherNotRenderable):
            render.render((HL + "\nsay('x')\n").encode())


if __name__ == "__main__":
    unittest.main(verbosity=2)
