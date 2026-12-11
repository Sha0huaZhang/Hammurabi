"""sniff.py 的边界测试。非规范。

运行：python3 cli/python/tests/test_sniff.py
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "hammc"))

import i18n  # noqa: E402

i18n.set_lang("zh")   # 断言的是中文文案

from sniff import (  # noqa: E402
    BOM,
    HEADER_MAX_BYTES,
    HeaderError,
    LauncherNotRenderable,
    UnsupportedVersionError,
    ensure_supported,
    sniff,
    split_body,
)


class ValidHeaderTest(unittest.TestCase):
    def test_minimal(self):
        h = sniff(b"%!HAM 0.2\n")
        self.assertEqual((h.major, h.minor), (0, 2))
        self.assertEqual(h.body_offset, 10)   # `%!HAM 0.2` + LF

    def test_header_only_without_trailing_lf(self):
        h = sniff(b"%!HAM 0.2")
        self.assertEqual(h.body_offset, 9)

    def test_body_offset(self):
        raw = b"%!HAM 0.2\n# title\n"
        self.assertEqual(split_body(raw, sniff(raw)), b"# title\n")

    def test_blank_line_after_header_is_body(self):
        raw = b"%!HAM 0.2\n\nbody"
        self.assertEqual(split_body(raw, sniff(raw)), b"\nbody")

    def test_multi_digit_version(self):
        h = sniff(b"%!HAM 12.345\n")
        self.assertEqual((h.major, h.minor), (12, 345))

    def test_zero_major_is_well_formed(self):
        self.assertEqual(sniff(b"%!HAM 0.1\n").major, 0)

    def test_bom_is_tolerated_and_excluded(self):
        raw = BOM + b"%!HAM 0.2\nbody"
        h = sniff(raw)
        self.assertEqual((h.major, h.minor), (0, 2))
        self.assertEqual(split_body(raw, h), b"body")

    def test_crlf_is_tolerated(self):
        raw = b"%!HAM 0.2\r\nbody"
        h = sniff(raw)
        self.assertEqual(h.body_offset, 11)
        self.assertEqual(split_body(raw, h), b"body")

    def test_trailing_whitespace_is_tolerated(self):
        for tail in (b" ", b"\t", b"  \t "):
            with self.subTest(tail=tail):
                self.assertEqual(sniff(b"%!HAM 0.2" + tail + b"\n").minor, 2)

    def test_bom_plus_crlf(self):
        raw = BOM + b"%!HAM 3.7\r\nbody"
        h = sniff(raw)
        self.assertEqual((h.major, h.minor, h.body_offset), (3, 7, 14))
        self.assertEqual(split_body(raw, h), b"body")


class NotHamTest(unittest.TestCase):
    CASES = {
        "empty": b"",
        "markdown": b"# heading\n",
        "html": b"<!DOCTYPE html>\n",
        "lowercase_magic": b"%!ham 1.0\n",
        "leading_space": b" %!HAM 0.2\n",
        "png": b"\x89PNG\r\n\x1a\n",
        "partial_magic": b"%!Z",
        "bom_only": BOM,
        "no_newline_no_magic": b"x" * HEADER_MAX_BYTES,
    }

    def test_returns_none(self):
        for name, raw in self.CASES.items():
            with self.subTest(name=name):
                self.assertIsNone(sniff(raw))


class MalformedHeaderTest(unittest.TestCase):
    CASES = {
        "magic_only": b"%!HAM",
        "magic_then_lf": b"%!HAM\n",
        "no_space": b"%!HAM1.0\n",
        "two_spaces": b"%!HAM  1.0\n",
        "tab_separator": b"%!HAM\t1.0\n",
        "missing_minor": b"%!HAM 1\n",
        "too_many_parts": b"%!HAM 0.2.3\n",
        "missing_major": b"%!HAM .0\n",
        "empty_minor": b"%!HAM 1.\n",
        "non_digit": b"%!HAM 1.a\n",
        "signed": b"%!HAM +1.0\n",
        "floatish": b"%!HAM 0.2e0\n",
        "leading_zero_major": b"%!HAM 01.0\n",
        "leading_zero_minor": b"%!HAM 0.02\n",
        "trailing_garbage": b"%!HAM 0.2 x\n",
        "too_many_digits": b"%!HAM 1234567890.0\n",
        "header_too_long": b"%!HAM " + b"1" * 60 + b"\n",
    }

    def test_raises(self):
        for name, raw in self.CASES.items():
            with self.subTest(name=name):
                with self.assertRaises(HeaderError):
                    sniff(raw)


class LauncherHeaderTest(unittest.TestCase):
    """`%!HL` 与 `%!HAM` 共用同一套头部规则，只是正文不同物种。"""

    def test_parsed_as_launcher(self):
        h = sniff(b"%!HL 0.2\n")
        self.assertTrue(h.launcher)
        self.assertEqual((h.major, h.minor), (0, 2))
        self.assertEqual(h.body_offset, 9)

    def test_ham_is_not_launcher(self):
        self.assertFalse(sniff(b"%!HAM 0.2\n").launcher)

    def test_with_shebang(self):
        h = sniff(b"#!/usr/bin/env hamc\n%!HL 0.2\n")
        self.assertTrue(h.launcher)
        self.assertEqual(h.body_offset, 29)

    def test_with_bom(self):
        self.assertTrue(sniff(b"\xef\xbb\xbf%!HL 0.2\n").launcher)

    def test_header_rules_are_shared(self):
        for raw in (b"%!HL", b"%!HL1.0\n", b"%!HL 1\n", b"%!HL 0.2.0\n"):
            with self.subTest(raw=raw):
                with self.assertRaises(HeaderError):
                    sniff(raw)

    def test_unsupported_generation(self):
        with self.assertRaises(UnsupportedVersionError):
            ensure_supported(sniff(b"%!HL 2.0\n"))

    def test_render_refuses_launcher(self):
        import render
        with self.assertRaises(LauncherNotRenderable) as ctx:
            render.render(b"%!HL 0.2\n\nsay('x')\n")
        msg = str(ctx.exception)
        self.assertIn("%!HL", msg)
        self.assertIn("hamc", msg)


class VersionDispatchTest(unittest.TestCase):
    def test_supported_major(self):
        h = sniff(b"%!HAM 0.2\n")
        self.assertIs(ensure_supported(h), h)
        self.assertEqual(ensure_supported(sniff(b"%!HAM 0.99\n")).minor, 99)

    def test_unsupported_major_fails_closed(self):
        h = sniff(b"%!HAM 2.0\n")
        self.assertEqual((h.major, h.minor), (2, 0))
        with self.assertRaises(UnsupportedVersionError):
            ensure_supported(h)

    def test_v1_files_are_rejected(self):
        # 0.2 取消了折行接续，1.x 文件的 `\` 含义会悄悄改变——必须显式拒绝
        h = sniff("%!HAM 1.0\n正文\n".encode())
        self.assertEqual((h.major, h.minor), (1, 0))
        with self.assertRaises(UnsupportedVersionError):
            ensure_supported(h)

    def test_error_message_reports_both_versions(self):
        h = sniff(b"%!HAM 2.0\n")
        with self.assertRaises(UnsupportedVersionError) as ctx:
            ensure_supported(h)
        message = str(ctx.exception)
        self.assertIn("2.0", message)
        self.assertIn("0.x", message)


class ShebangTest(unittest.TestCase):
    SHEBANG = b"#!/usr/bin/env hamc\n"

    def test_shebang_then_header(self):
        h = sniff(self.SHEBANG + b"%!HAM 0.2\n")
        self.assertEqual((h.major, h.minor), (0, 2))
        self.assertEqual(h.body_offset, len(self.SHEBANG) + 10)

    def test_shebang_excluded_from_body(self):
        body = b"# title\n"
        raw = self.SHEBANG + b"%!HAM 0.2\n" + body
        self.assertEqual(split_body(raw, sniff(raw)), body)

    def test_shebang_with_arguments(self):
        raw = b"#!/usr/bin/env -S hamc --render\n%!HAM 0.2\nbody"
        self.assertEqual(split_body(raw, sniff(raw)), b"body")

    def test_shebang_crlf(self):
        raw = b"#!/usr/bin/env hamc\r\n%!HAM 0.2\r\nbody"
        h = sniff(raw)
        self.assertEqual((h.major, h.minor), (0, 2))
        self.assertEqual(split_body(raw, h), b"body")

    def test_shebang_after_bom(self):
        raw = BOM + self.SHEBANG + b"%!HAM 0.2\nbody"
        h = sniff(raw)
        self.assertEqual(h.major, 0)
        self.assertEqual(split_body(raw, h), b"body")

    def test_shebang_alone_is_not_ham(self):
        self.assertIsNone(sniff(self.SHEBANG))

    def test_shebang_without_lf_is_not_ham(self):
        self.assertIsNone(sniff(b"#!/usr/bin/env hamc"))

    def test_shebang_then_non_magic_is_not_ham(self):
        self.assertIsNone(sniff(self.SHEBANG + b"# title\n"))

    def test_shebang_too_long_is_not_ham(self):
        self.assertIsNone(sniff(b"#!" + b"x" * 200 + b"\n%!HAM 0.2\n"))

    def test_shebang_then_malformed_header_raises(self):
        with self.assertRaises(HeaderError):
            sniff(self.SHEBANG + b"%!HAM1.0\n")

    def test_shebang_then_unsupported_major(self):
        h = sniff(self.SHEBANG + b"%!HAM 2.0\n")
        self.assertEqual(h.major, 2)
        with self.assertRaises(UnsupportedVersionError):
            ensure_supported(h)

    def test_bare_hash_bang_prefix_counts_as_shebang(self):
        raw = b"#!\n%!HAM 0.2\nbody"
        self.assertEqual(split_body(raw, sniff(raw)), b"body")


if __name__ == "__main__":
    unittest.main(verbosity=2)
