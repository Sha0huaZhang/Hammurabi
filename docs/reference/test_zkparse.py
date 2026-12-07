"""docs/reference/zkparse.py 的测试。非规范。

运行：python3 docs/reference/test_zkparse.py
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from zkparse import (  # noqa: E402
    Blank,
    Fence,
    Line,
    LineAttr,
    Inline,
    Para,
    Text,
    ZkError,
    fold,
    parse_blocks,
    parse_inline,
    parse_para,
    split_lines,
)

KNOWN = frozenset({"note", "ref", "b"})


def render(raw: str) -> str:
    """把块树摊平成可比较的文本。空行记为空行，围栏记为 {name:...}。"""
    return "\n".join(render_nodes(parse_blocks(split_lines(raw))))


def render_nodes(nodes) -> list[str]:
    lines: list[str] = []
    for n in nodes:
        if isinstance(n, Blank):
            lines.extend([""] * n.count)
        elif isinstance(n, Para):
            lines.extend(fold(n.lines).split("\n"))
        elif isinstance(n, Fence):
            inner = "\n".join(render_nodes(n.body))
            lines.append("{" + n.name + ":" + inner + "}")
    return lines


class SplitLinesTest(unittest.TestCase):
    def test_crlf(self):
        self.assertEqual(split_lines("a\r\nb\r\n"), ["a", "b"])

    def test_trailing_newline_is_not_a_blank_line(self):
        self.assertEqual(split_lines("a\n"), ["a"])

    def test_trailing_spaces_stripped(self):
        self.assertEqual(split_lines("a   \nb      \n"), ["a", "b"])

    def test_leading_spaces_kept(self):
        self.assertEqual(split_lines("  a\n"), ["  a"])

    def test_tab_rejected(self):
        with self.assertRaises(ZkError):
            split_lines("\ta\n")
        with self.assertRaises(ZkError):
            split_lines("a\tb\n")


class BlankLineTest(unittest.TestCase):
    def test_single_blank_between_blocks(self):
        self.assertEqual(render("a\n\nb"), ["a", "", "b"] and "a\n\nb")

    def test_three_blanks_preserved(self):
        self.assertEqual(render("a\n\n\n\nb"), "a\n\n\n\nb")

    def test_blank_inside_fence_leading_and_trailing(self):
        self.assertEqual(render("::: note\n\na\n\n:::"), "{note:\na\n}")

    def test_blanks_inside_fence_preserved_exactly(self):
        self.assertEqual(render("::: note\na\n\n\nb\n:::"), "{note:a\n\n\nb}")

    def test_blank_node_count(self):
        blocks = parse_blocks(split_lines("a\n\n\nb"))
        self.assertEqual([type(n).__name__ for n in blocks], ["Para", "Blank", "Para"])
        self.assertEqual(blocks[1].count, 2)


class FoldTest(unittest.TestCase):
    def test_single_newline_is_hard_break(self):
        self.assertEqual(fold(["abc", "def"]), "abc\ndef")

    def test_join_inserts_space_between_ascii(self):
        self.assertEqual(fold(["foo\\", "bar"]), "foo bar")

    def test_join_no_space_before_cjk(self):
        self.assertEqual(fold(["这是第一句。\\", "这是第二句。"]), "这是第一句。这是第二句。")

    def test_join_latin_to_cjk_no_space(self):
        self.assertEqual(fold(["foo\\", "中文"]), "foo中文")

    def test_parity_two_backslashes(self):
        self.assertEqual(fold(["foo\\\\", "bar"]), "foo\\\nbar")

    def test_parity_three_backslashes(self):
        self.assertEqual(fold(["foo\\\\\\", "bar"]), "foo\\bar")

    def test_escape_punctuation(self):
        self.assertEqual(fold(["a\\@b"]), "a@b")

    def test_backslash_before_letter_is_literal(self):
        self.assertEqual(fold(["a\\db"]), "a\\db")

    def test_internal_spaces_preserved(self):
        self.assertEqual(fold(["a    b"]), "a    b")

    def test_indented_continuation_stripped(self):
        self.assertEqual(fold(["foo\\", "   bar"]), "foo bar")

    def test_indentation_kept_without_continuation(self):
        self.assertEqual(fold(["x", "   缩进"]), "x\n   缩进")


class BlockTest(unittest.TestCase):
    def test_blank_line_splits_blocks(self):
        self.assertEqual(render("a\n\nb"), "a\n\nb")

    def test_fence(self):
        self.assertEqual(render("::: note\nhi\n:::"), "{note:hi}")

    def test_fence_crlf(self):
        self.assertEqual(render("::: note\r\nhi\r\n:::\r\n"), "{note:hi}")

    def test_nested_fence(self):
        self.assertEqual(render(":::: note\n::: ref\nx\n:::\n::::"), "{note:{ref:x}}")

    def test_unclosed_fence_raises(self):
        with self.assertRaises(ZkError):
            parse_blocks(split_lines("::: note\nhi"))

    def test_mismatched_colons_raise(self):
        with self.assertRaises(ZkError):
            parse_blocks(split_lines(":::: note\nx\n:::"))

    def test_missing_space_after_colons_raises(self):
        with self.assertRaises(ZkError):
            parse_blocks(split_lines(":::note\nx\n:::"))

    def test_stray_close_raises(self):
        with self.assertRaises(ZkError):
            parse_blocks(split_lines(":::"))

    def test_paragraph_breaks_at_fence(self):
        self.assertEqual(render("a\n::: note\nx\n:::\nb"), "a\n{note:x}\nb")


class InlineTest(unittest.TestCase):
    def test_bare(self):
        self.assertEqual(parse_inline("@note", KNOWN), [Inline("note", "bare", None)])

    def test_paren(self):
        self.assertEqual(parse_inline("@ref(id)", KNOWN), [Inline("ref", "paren", "id")])

    def test_bracket(self):
        self.assertEqual(parse_inline("@b[加粗]", KNOWN), [Inline("b", "bracket", "加粗")])

    def test_nested_parens(self):
        self.assertEqual(parse_inline("@ref(a(b)c)", KNOWN), [Inline("ref", "paren", "a(b)c")])

    def test_unknown_directive_raises(self):
        with self.assertRaises(ZkError):
            parse_inline("@nope", KNOWN)

    def test_preceded_by_alnum_is_literal(self):
        self.assertEqual(parse_inline("a@b.com", KNOWN), [Text("a@b.com")])

    def test_unclosed_raises(self):
        with self.assertRaises(ZkError):
            parse_inline("@ref(oops", KNOWN)

    def test_escaped_at_is_literal(self):
        self.assertEqual(parse_inline("\\@note", KNOWN), [Text("@note")])

    def test_text_and_inline_mix(self):
        got = parse_inline("见 @ref(a) 与 @note", KNOWN)
        self.assertEqual(len(got), 4)


class LineAttrTest(unittest.TestCase):
    def test_center(self):
        self.assertEqual(parse_para(["^center 居中"]), [LineAttr("center", "居中")])

    def test_right_and_left(self):
        self.assertEqual(parse_para(["^right 右"]), [LineAttr("right", "右")])
        self.assertEqual(parse_para(["^left 左"]), [LineAttr("left", "左")])

    def test_leading_space_prevents_attribute(self):
        # 行首空格是内容（§6.3 空白第 1 条），故 ^ 不在行首，不是属性
        self.assertEqual(parse_para(["  ^center x"]), [Line("  ^center x")])

    def test_midline_caret_is_literal(self):
        self.assertEqual(parse_para(["2^10"]), [Line("2^10")])

    def test_escaped_caret_is_literal(self):
        self.assertEqual(parse_para(["\\^center x"]), [Line("^center x")])

    def test_unknown_attribute_raises(self):
        with self.assertRaises(ZkError):
            parse_para(["^nope x"])

    def test_attribute_survives_folding(self):
        self.assertEqual(parse_para(["^center 折行\\", "内容"]), [LineAttr("center", "折行内容")])

    def test_missing_space_is_not_attribute(self):
        self.assertEqual(parse_para(["^center居中"]), [Line("^center居中")])

    def test_logical_line_split(self):
        self.assertEqual(parse_para(["a", "^center b"]), [Line("a"), LineAttr("center", "b")])


if __name__ == "__main__":
    unittest.main(verbosity=2)
