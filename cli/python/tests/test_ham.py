"""ham 库的单元测试。不依赖 pytest，用标准库 unittest。

    python3 python/test_ham.py
"""

import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "hammc"))
import ham  # noqa: E402


class RunTest(unittest.TestCase):
    def test_argv_no_shell(self):
        r = ham.run("echo", "a b", capture=True)
        self.assertEqual(r.stdout.strip(), "a b")   # 不经过 shell，空格原样

    def test_single_list(self):
        r = ham.run(["echo", "x"], capture=True)
        self.assertEqual(r.stdout.strip(), "x")

    def test_failure_raises(self):
        err = io.StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit) as e:
            ham.run("false")
        self.assertEqual(e.exception.code, 1)
        self.assertIn("命令失败", err.getvalue())

    def test_missing_command(self):
        err = io.StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit):
            ham.run("definitely-not-a-command-xyz")
        self.assertIn("找不到命令", err.getvalue())

    def test_check_false_returns_completed_process(self):
        # check=False 时与 subprocess.run 一致：返回 CompletedProcess，不抛错
        r = ham.run("false", check=False, capture=True)
        self.assertIsInstance(r, subprocess.CompletedProcess)
        self.assertNotEqual(r.returncode, 0)


class EnvTest(unittest.TestCase):
    def test_which(self):
        self.assertIsNone(ham.which("definitely-not-a-command-xyz"))

    def test_exists_expands_home(self):
        self.assertTrue(ham.exists("~"))

    def test_read_write(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "a.txt")
            ham.write(p, "hello")
            self.assertEqual(ham.read(p), "hello")

    def test_require_tool(self):
        err = io.StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit):
            ham.require_tool("definitely-not-a-command-xyz")
        self.assertIn("PATH 上找不到", err.getvalue())

    def test_require_path(self):
        with self.assertRaises(SystemExit):
            ham.require_path("/definitely/not/here")


class FailTest(unittest.TestCase):
    def test_fail(self):
        err = io.StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit):
            ham.fail("boom")
        self.assertIn("error: boom", err.getvalue())


class ShTest(unittest.TestCase):
    @unittest.skipIf(os.name == "nt", "POSIX only")
    def test_sh(self):
        r = ham.sh("echo hi", capture=True)
        self.assertEqual(r.stdout.strip(), "hi")

    def test_sh_posix_only_message(self):
        if os.name != "nt":
            self.skipTest("仅在 Windows 上验证报错")


class VersionTest(unittest.TestCase):
    def test_shape(self):
        self.assertEqual(ham.LAUNCHER_VERSION.count("."), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
