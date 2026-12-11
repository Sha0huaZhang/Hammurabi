"""`hamc` CLI 的输出决策与参数解析的单元测试。

    python3 python/test_hamc.py

这里测的是**决策**，不是终端。真正的 tty 行为无法在 crosscheck 里比对——
子进程的 stdout 一律是管道，两边都会走"输出 HTML"那条分支，
所以"终端里开浏览器"这条规则过去一直是没人验的（Python 版曾经根本没实现它）。
"""

import ast
import glob
import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "hammc"))

import hamc  # noqa: E402  —— 它会把 hammc 与 tests 一并放进 sys.path
import i18n  # noqa: E402

i18n.set_lang("zh")


def opts(**kw):
    base = {"output": None, "open": False, "stdout": False, "plain": False,
            "serve": False, "edit": False, "port": 8712,
            "port_given": False, "positionals": []}
    base.update(kw)
    return base


class DecideOutputTest(unittest.TestCase):
    """规则与 Swift 版逐条对齐：终端开会话，管道出 HTML。"""

    def test_terminal_opens_browser(self):
        target, open_after = hamc.decide_output(opts(), tty=True)
        self.assertIsNone(target)          # 目标交给临时目录那一步
        self.assertTrue(open_after)

    def test_pipe_prints_html(self):
        target, open_after = hamc.decide_output(opts(), tty=False)
        self.assertIsNone(target)
        self.assertFalse(open_after)

    def test_stdout_beats_terminal(self):
        _, open_after = hamc.decide_output(opts(stdout=True), tty=True)
        self.assertFalse(open_after)

    def test_output_option_beats_terminal(self):
        target, open_after = hamc.decide_output(opts(output="o.html"), tty=True)
        self.assertEqual(target, "o.html")
        self.assertFalse(open_after)

    def test_explicit_open_wins(self):
        _, open_after = hamc.decide_output(opts(open=True), tty=False)
        self.assertTrue(open_after)

    def test_output_with_open(self):
        target, open_after = hamc.decide_output(opts(output="o.html", open=True), tty=False)
        self.assertEqual(target, "o.html")
        self.assertTrue(open_after)


class ParseArgsTest(unittest.TestCase):
    def test_output_forms(self):
        for argv in (["-o", "x.html", "a.ham"],
                     ["--output", "x.html", "a.ham"],
                     ["--output=x.html", "a.ham"],
                     ["a.ham", "-o", "x.html"]):
            with self.subTest(argv=argv):
                got = hamc.parse_args(argv)
                self.assertEqual(got["output"], "x.html")
                self.assertEqual(got["positionals"], ["a.ham"])

    def test_flags(self):
        got = hamc.parse_args(["a.ham", "--open", "--stdout", "--plain"])
        self.assertEqual((got["open"], got["stdout"], got["plain"]), (True, True, True))

    def test_unknown_option_is_usage_error(self):
        with self.assertRaises(SystemExit) as ctx:
            hamc.parse_args(["a.ham", "--bogus"])
        self.assertEqual(ctx.exception.code, 2)

    def test_lowercase_v_points_at_uppercase(self):
        with self.assertRaises(SystemExit) as ctx:
            hamc.parse_args(["-v"])
        self.assertEqual(ctx.exception.code, 2)

    def test_output_without_value_is_usage_error(self):
        with self.assertRaises(SystemExit) as ctx:
            hamc.parse_args(["-o"])
        self.assertEqual(ctx.exception.code, 2)

    def test_serve_flag_and_default_port(self):
        got = hamc.parse_args(["a.ham", "--serve"])
        self.assertTrue(got["serve"])
        self.assertEqual(got["port"], 8712)

    def test_port_both_spellings(self):
        self.assertEqual(hamc.parse_args(["--serve", "--port", "9000"])["port"], 9000)
        self.assertEqual(hamc.parse_args(["--serve", "--port=9001"])["port"], 9001)
        self.assertEqual(hamc.parse_args(["--serve", "--port", "0"])["port"], 0)

    def test_port_rejects_non_number_and_range(self):
        for bad in ("abc", "-1", "70000"):
            with self.assertRaises(SystemExit) as ctx:
                hamc.parse_args(["--port", bad])
            self.assertEqual(ctx.exception.code, 2)

    def test_data_dir_follows_frozen_layout(self):
        """冻结后 `__file__` 指向 exe 内部的临时路径，资源必须走 _MEIPASS。

        这条能在 macOS 上测：它验的是**判断逻辑**，不是真的打包。
        """
        import apppaths
        self.assertFalse(apppaths.frozen())
        self.assertEqual(apppaths.data_dir(),
                         os.path.dirname(os.path.abspath(apppaths.__file__)))

        sys.frozen = True
        sys._MEIPASS = os.path.join(os.sep, "fake-meipass")
        try:
            self.assertTrue(apppaths.frozen())
            self.assertEqual(apppaths.data_dir(),
                             os.path.join(sys._MEIPASS, "hammc"))
        finally:
            del sys.frozen
            del sys._MEIPASS

    def test_no_message_needs_more_than_gbk(self):
        """Windows 的中文控制台是 cp936；**重定向或管道**时 Python 用该编码写盘，

        GBK 编不出的字符会直接 UnicodeEncodeError 把命令打断。
        帮助文本里的 `⌘`(U+2318) 就是这样炸掉 `hamc --help --lang zh` 的——
        而真实控制台不会崩，所以只有重定向时才暴露。这里静态扫一遍所有
        用户可见字符串（跳过 docstring），把这一类问题挡在门口。
        """
        def docstring_ids(tree):
            out = set()
            for node in ast.walk(tree):
                if isinstance(node, (ast.Module, ast.FunctionDef,
                                     ast.AsyncFunctionDef, ast.ClassDef)):
                    body = getattr(node, "body", [])
                    if (body and isinstance(body[0], ast.Expr)
                            and isinstance(body[0].value, ast.Constant)
                            and isinstance(body[0].value.value, str)):
                        out.add(id(body[0].value))
            return out

        paths = [os.path.join(hamc.HERE, "hamc.py"), os.path.join(hamc.HERE, "ham.py")]
        ref = os.path.normpath(hamc.REF)
        paths += [p for p in glob.glob(os.path.join(ref, "*.py"))
                  if not os.path.basename(p).startswith("test_")]

        bad = []
        for path in paths:
            with open(path, encoding="utf-8") as fh:
                tree = ast.parse(fh.read())
            skip = docstring_ids(tree)
            for node in ast.walk(tree):
                if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
                    continue
                if id(node) in skip:
                    continue
                for ch in node.value:
                    try:
                        ch.encode("gbk")
                    except UnicodeEncodeError:
                        bad.append(f"{os.path.basename(path)}:{node.lineno} "
                                   f"{ch!r} (U+{ord(ch):04X})")
        self.assertEqual(bad, [], "这些字符在中文 Windows 上会被编码打断：" + "; ".join(bad))

    def test_every_module_supports_python39(self):
        """发布包声明「python3 3.9 以上」，但 `str | None` 这类 PEP 604 写法

        在 3.9 上是**运行时**求值，会在 import 阶段直接 TypeError。靠
        `from __future__ import annotations` 把它们变成字符串才安全。

        i18n.py 曾经漏了这行，结果 macOS 自带的 3.9.6 上 `hamc --version`
        一起步就崩——而 CI 全是 3.12，看不出来。所以这里静态扫一遍：
        只要用了 `|` 注解，就必须有 future 声明。
        """
        paths = [os.path.join(hamc.HERE, "hamc.py"), os.path.join(hamc.HERE, "ham.py")]
        paths += [p for p in glob.glob(os.path.join(os.path.normpath(hamc.REF), "*.py"))
                  if not os.path.basename(p).startswith("test_")]
        bad = []
        for path in paths:
            with open(path, encoding="utf-8") as fh:
                src = fh.read()
            if "from __future__ import annotations" in src:
                continue
            tree = ast.parse(src)
            for node in ast.walk(tree):
                ann = getattr(node, "annotation", None)
                if ann is None:
                    continue
                if any(isinstance(n, ast.BinOp) and isinstance(n.op, ast.BitOr)
                       for n in ast.walk(ann)):
                    bad.append(f"{os.path.basename(path)}:{node.lineno}")
        self.assertEqual(bad, [], "这些注解在 Python 3.9 上会 TypeError：" + "; ".join(bad))

    def test_cli_survives_gbk_redirect(self):
        """在 cp936 下重定向输出，帮助与报错都不能崩（rc 必须是 0/1，不是 1 里那种 traceback）。"""
        env = dict(os.environ, PYTHONIOENCODING="gbk")
        r = subprocess.run([sys.executable, os.path.join(hamc.HERE, "hamc.py"),
                            "--lang", "zh", "--help"],
                           capture_output=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr.decode("utf-8", "replace")[-400:])
        r = subprocess.run([sys.executable, os.path.join(hamc.HERE, "hamc.py"),
                            "--lang", "zh", "--bogus-flag"],
                           capture_output=True, env=env)
        self.assertEqual(r.returncode, 2, r.stderr.decode("utf-8", "replace")[-400:])

    def test_frozen_selftest_passes(self):
        """冻结构建用这条自检代替整套单测，所以它自己不能坏。"""
        self.assertEqual(hamc.cmd_selftest(), 0)

    def test_port_without_value_is_usage_error(self):
        with self.assertRaises(SystemExit) as ctx:
            hamc.parse_args(["--port"])
        self.assertEqual(ctx.exception.code, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
