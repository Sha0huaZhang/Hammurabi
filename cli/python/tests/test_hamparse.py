"""hamparse.py 的测试。非规范。

运行：python3 cli/python/tests/test_hamparse.py
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                "..", "hammc"))

import i18n  # noqa: E402

i18n.set_lang("zh")   # 断言的是中文文案

from hamparse import (  # noqa: E402
    Blank,
    Bold,
    Code,
    CodeBlock,
    Fence,
    Italic,
    Heading,
    Image,
    Inline,
    Line,
    Link,
    LineAttr,
    List,
    ListItem,
    Para,
    Quote,
    Ruby,
    Strike,
    Table,
    Text,
    HamError,
    fold,
    parse_blocks,
    parse_inline,
    parse_para,
    split_lines,
)

KNOWN = frozenset({"Note", "Ref", "Bold"})


def render_nodes(nodes) -> list[str]:
    lines: list[str] = []
    for n in nodes:
        if isinstance(n, Blank):
            lines.extend([""] * n.count)
        elif isinstance(n, Para):
            lines.extend(fold(n.lines).split("\n"))
        elif isinstance(n, Fence):
            lines.append("{" + n.name + ":" + "\n".join(render_nodes(n.body)) + "}")
    return lines


def render(raw: str) -> str:
    return "\n".join(render_nodes(parse_blocks(split_lines(raw))))


class SplitLinesTest(unittest.TestCase):
    def test_crlf(self):
        self.assertEqual(split_lines("a\r\nb\r\n"), ["a", "b"])

    def test_trailing_newline_is_not_a_blank_line(self):
        self.assertEqual(split_lines("a\n"), ["a"])

    def test_trailing_spaces_stripped(self):
        self.assertEqual(split_lines("a   \nb      \n"), ["a", "b"])

    def test_leading_spaces_kept(self):
        self.assertEqual(split_lines("  a\n"), ["  a"])

    def test_tab_kept_by_split_lines(self):
        # TAB 的拒绝移至块层（代码块内允许，§6.3）
        self.assertEqual(split_lines("\ta\n"), ["\ta"])
        self.assertEqual(split_lines("a\tb\n"), ["a\tb"])

    def test_tab_rejected_outside_code_block(self):
        with self.assertRaises(HamError):
            parse_blocks(split_lines("\ta\n"))
        with self.assertRaises(HamError):
            parse_blocks(split_lines("a\tb\n"))


class SpaceWhitelistTest(unittest.TestCase):
    """正文只接受 U+0020 与 U+3000；其余有宽度的空格一律拒绝（§6.3）。"""

    OK = ["  半角两格", "\u3000\u3000全角两格", "a b", "a\u3000b"]

    BAD = {
        "不换行空格": "a\u00a0b",
        "EN SPACE": "a\u2002b",
        "EM SPACE": "a\u2003b",
        "THIN SPACE": "a\u2009b",
        "HAIR SPACE": "a\u200ab",
        "窄不换行": "a\u202fb",
        "行分隔符": "a\u2028b",
        "段分隔符": "a\u2029b",
    }

    def test_allowed(self):
        for s in self.OK:
            with self.subTest(s=s):
                parse_blocks(split_lines(s + "\n"))

    def test_rejected_with_char_name(self):
        for name, s in self.BAD.items():
            with self.subTest(name=name):
                with self.assertRaises(HamError) as ctx:
                    parse_blocks(split_lines(s + "\n"))
                msg = str(ctx.exception)
                self.assertIn("不允许的空白字符", msg)
                self.assertIn("U+", msg)

    def test_allowed_inside_code_block(self):
        got = parse_blocks(split_lines("```\na\u00a0b\n```"))
        self.assertIn("\u00a0", got[0].lines[0])


class BlankLineTest(unittest.TestCase):
    def test_single_blank_between_blocks(self):
        self.assertEqual(render("a\n\nb"), "a\n\nb")

    def test_three_blanks_preserved(self):
        self.assertEqual(render("a\n\n\n\nb"), "a\n\n\n\nb")

    def test_blank_inside_fence_leading_and_trailing(self):
        self.assertEqual(render("::: Note\n\na\n\n:::"), "{Note:\na\n}")

    def test_blanks_inside_fence_preserved_exactly(self):
        self.assertEqual(render("::: Note\na\n\n\nb\n:::"), "{Note:a\n\n\nb}")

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

    def test_join_after_punctuation_inserts_space(self):
        self.assertEqual(fold(["way:\\", "macOS"]), "way: macOS")

    def test_join_after_emphasis_marker_inserts_space(self):
        self.assertEqual(fold(["all **105**\\", "unversioned"]), "all **105** unversioned")

    def test_join_cjk_punctuation_no_space(self):
        self.assertEqual(fold(["（注）\\", "继续"]), "（注）继续")

    def test_parity_two_backslashes(self):
        self.assertEqual(fold(["foo\\\\", "bar"]), "foo\\\nbar")

    def test_parity_three_backslashes(self):
        # 3 个反斜杠 = 1 个字面反斜杠 + 接续；英文接续补空格
        self.assertEqual(fold(["foo\\\\\\", "bar"]), "foo\\ bar")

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
    def test_fence(self):
        self.assertEqual(render("::: Note\nhi\n:::"), "{Note:hi}")

    def test_fence_crlf(self):
        self.assertEqual(render("::: Note\r\nhi\r\n:::\r\n"), "{Note:hi}")

    def test_nested_fence(self):
        self.assertEqual(render(":::: Note\n::: Aside\nx\n:::\n::::"), "{Note:{Aside:x}}")

    def test_unclosed_fence_raises(self):
        with self.assertRaises(HamError):
            parse_blocks(split_lines("::: Note\nhi"))

    def test_mismatched_colons_raise(self):
        with self.assertRaises(HamError):
            parse_blocks(split_lines(":::: Note\nx\n:::"))

    def test_missing_space_after_colons_raises(self):
        with self.assertRaises(HamError):
            parse_blocks(split_lines(":::Note\nx\n:::"))

    def test_lowercase_fence_name_raises(self):
        # 名字必须 PascalCase；小写不是合法名字，故 :::note 走同一路报错
        with self.assertRaises(HamError):
            parse_blocks(split_lines("::: note\nx\n:::"))

    def test_stray_close_raises(self):
        with self.assertRaises(HamError):
            parse_blocks(split_lines(":::"))

    def test_paragraph_breaks_at_fence(self):
        self.assertEqual(render("a\n::: Note\nx\n:::\nb"), "a\n{Note:x}\nb")


class CjkTableTest(unittest.TestCase):
    """CJK 表来自 testdata/cjk-ranges.txt（Perl 生成），不是手写区间。

    手写那张表曾漏掉 U+2E80–U+2FD5、U+32D0–U+33FF 与全部扩展 B 汉字，
    而两套实现共用同一张错表，所以 crosscheck 一直是绿的。
    """

    def test_ranges_are_sane(self):
        from hamparse import _CJK_RANGES
        self.assertGreater(len(_CJK_RANGES), 20)
        prev_hi = -1
        for lo, hi in _CJK_RANGES:
            self.assertLess(lo, hi + 1)
            self.assertGreater(lo, prev_hi, "区间必须升序且不重叠")
            prev_hi = hi

    def test_samples(self):
        from hamparse import _is_cjk
        for ch in "中あアーの々〇、。":          # 应当算 CJK
            self.assertTrue(_is_cjk(ch), ch)
        for ch in "A 한 ":                    # 韩文用空格分词，不算
            self.assertFalse(_is_cjk(ch), ch)

    def test_astral_han(self):
        from hamparse import _is_cjk
        self.assertTrue(_is_cjk("\U00020000"))    # 扩展 B 第一个汉字

    def test_matches_data_file(self):
        # 数据文件是真理源；解析出的区间必须与它逐条一致
        import os
        from hamparse import _CJK_RANGES
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "..", "hammc", "testdata", "cjk-ranges.txt")
        expected = []
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                lo, hi = line.split()
                expected.append((int(lo, 16), int(hi, 16)))
        self.assertEqual(_CJK_RANGES, expected)


class HeadingTest(unittest.TestCase):
    def test_levels(self):
        self.assertEqual(parse_blocks(split_lines("# H1")), [Heading(1, "H1")])
        self.assertEqual(parse_blocks(split_lines("## H2")), [Heading(2, "H2")])
        self.assertEqual(parse_blocks(split_lines("###### H6")), [Heading(6, "H6")])

    def test_requires_exactly_one_space(self):
        self.assertEqual(parse_blocks(split_lines("#H1")), [Para(["#H1"])])
        self.assertEqual(parse_blocks(split_lines("#  H1")), [Heading(1, " H1")])

    def test_seven_hashes_is_text(self):
        self.assertEqual(parse_blocks(split_lines("#######x")), [Para(["#######x"])])

    def test_digit_after_hash_is_text(self):
        self.assertEqual(parse_blocks(split_lines("#1 问题")), [Para(["#1 问题"])])

    def test_hash_alone_is_text(self):
        # 行尾空白被 strip 后变 "#"，不是标题
        self.assertEqual(parse_blocks(split_lines("# \n")), [Para(["#"])])

    def test_heading_does_not_continue(self):
        with self.assertRaises(HamError):
            parse_blocks(split_lines("# 标题\\"))

    def test_heading_terminates_paragraph(self):
        blocks = parse_blocks(split_lines("正文\n# 标题\n后续"))
        self.assertEqual([type(b).__name__ for b in blocks], ["Para", "Heading", "Para"])

    def test_escape_in_heading(self):
        self.assertEqual(parse_blocks(split_lines("# A\\#B")), [Heading(1, "A#B")])

    def test_heading_inside_fence(self):
        blocks = parse_blocks(split_lines("::: Note\n# H\n:::"))
        self.assertEqual(blocks[0].body, [Heading(1, "H")])

    def test_trailing_hash_kept(self):
        self.assertEqual(parse_blocks(split_lines("# 标题 #")), [Heading(1, "标题 #")])

    def test_heading_takes_alignment_attribute(self):
        got = parse_blocks(split_lines("## ^Right 附录"))
        self.assertEqual(got, [Heading(2, "附录", LineAttr("Right", "附录"))])

    def test_heading_takes_indent_attribute(self):
        got = parse_blocks(split_lines("# ^Indent=2 标题"))
        self.assertEqual(got, [Heading(1, "标题", LineAttr("Indent", "标题", 2))])

    def test_heading_rejects_size(self):
        # # 的级别已决定字号，^Size 叠加会冲突
        with self.assertRaises(HamError) as ctx:
            parse_blocks(split_lines("## ^Size=1 标题"))
        self.assertIn("^Size", str(ctx.exception))

    def test_heading_attribute_errors_like_paragraph(self):
        for src in ("# ^Nope x", "# ^Center", "# ^Indent=0 x"):
            with self.assertRaises(HamError, msg=src):
                parse_blocks(split_lines(src))

    def test_caret_digit_after_hash_is_text(self):
        self.assertEqual(parse_blocks(split_lines("# ^2 次方")), [Heading(1, "^2 次方")])


class FigureTest(unittest.TestCase):
    def test_caption_extracted(self):
        got = parse_blocks(split_lines("::: Figure\n![a](b.png)\n^Caption 图注\n:::"))
        self.assertEqual(got[0].name, "Figure")
        self.assertEqual(got[0].caption, "图注")
        # 图注行已从块体摘除，只剩图片段落
        self.assertEqual(len(got[0].body), 1)

    def test_caption_required(self):
        with self.assertRaises(HamError) as ctx:
            parse_blocks(split_lines("::: Figure\n![a](b.png)\n:::"))
        self.assertIn("缺少 ^Caption", str(ctx.exception))

    def test_caption_unique(self):
        with self.assertRaises(HamError) as ctx:
            parse_blocks(split_lines("::: Figure\n^Caption a\n^Caption b\n:::"))
        self.assertIn("只能有一条", str(ctx.exception))

    def test_caption_outside_figure_rejected(self):
        for src in ("^Caption 外面", "::: Note\n^Caption 里\n:::"):
            with self.assertRaises(HamError, msg=src) as ctx:
                parse_blocks(split_lines(src))
            self.assertIn("只能出现在", str(ctx.exception))

    def test_caption_cannot_continue(self):
        with self.assertRaises(HamError) as ctx:
            parse_blocks(split_lines("::: Figure\n^Caption 一半\\\n一半\n:::"))
        self.assertIn("不能折行接续", str(ctx.exception))

    def test_caption_needs_content(self):
        with self.assertRaises(HamError):
            parse_blocks(split_lines("::: Figure\n^Caption\n:::"))


class FenceNameTest(unittest.TestCase):
    BLOCKS = frozenset({"Note", "Warning"})

    def test_known_name_accepted(self):
        got = parse_blocks(split_lines("::: Note\nx\n:::"), self.BLOCKS)
        self.assertEqual(got[0].name, "Note")

    def test_unknown_name_rejected_when_registry_given(self):
        with self.assertRaises(HamError) as ctx:
            parse_blocks(split_lines("::: Whatever\nx\n:::"), self.BLOCKS)
        self.assertIn("未知块名", str(ctx.exception))

    def test_permissive_when_no_registry(self):
        # 显式传 None 才关闭校验；默认即 1.0 注册表
        got = parse_blocks(split_lines("::: Whatever\nx\n:::"), None)
        self.assertEqual(got[0].name, "Whatever")

    def test_unknown_name_rejected_by_default(self):
        with self.assertRaises(HamError) as ctx:
            parse_blocks(split_lines("::: Whatever\nx\n:::"))
        self.assertIn("未知块名", str(ctx.exception))

    def test_registry_names_all_accepted(self):
        # Figure 需要 ^Caption，单独在 FigureTest 里测
        for name in ("Note", "Warning", "Tip", "Aside", "Epigraph"):
            got = parse_blocks(split_lines(f"::: {name}\nx\n:::"))
            self.assertEqual(got[0].name, name)

    def test_rule_accepts_empty_body(self):
        got = parse_blocks(split_lines("::: Rule\n:::"))
        self.assertEqual((got[0].name, got[0].body), ("Rule", []))

    def test_rule_rejects_content(self):
        with self.assertRaises(HamError) as ctx:
            parse_blocks(split_lines("::: Rule\nx\n:::"))
        self.assertIn("不接受内容", str(ctx.exception))

    def test_block_takes_no_extra_argument(self):
        with self.assertRaises(HamError) as ctx:
            parse_blocks(split_lines("::: Note 标题\nx\n:::"))
        self.assertIn("附加参数", str(ctx.exception))

    def test_lowercase_name_is_pascal_case_error(self):
        with self.assertRaises(HamError) as ctx:
            parse_blocks(split_lines("::: note\nx\n:::"), self.BLOCKS)
        msg = str(ctx.exception)
        self.assertIn("PascalCase", msg)
        self.assertIn("::: Note", msg)        # 大小写建议（含分隔空格）

    def test_missing_space_is_space_error(self):
        with self.assertRaises(HamError) as ctx:
            parse_blocks(split_lines(":::Note\nx\n:::"), self.BLOCKS)
        self.assertIn("空格", str(ctx.exception))
        self.assertNotIn("PascalCase", str(ctx.exception))

    def test_trailing_content_rejected(self):
        with self.assertRaises(HamError) as ctx:
            parse_blocks(split_lines("::: Note title=x\nx\n:::"), self.BLOCKS)
        self.assertIn("附加参数", str(ctx.exception))


class InlineTest(unittest.TestCase):
    def test_bare(self):
        self.assertEqual(parse_inline("@Note", KNOWN), [Inline("Note", "bare", None)])

    def test_paren(self):
        self.assertEqual(parse_inline("@Ref(id)", KNOWN), [Inline("Ref", "paren", "id")])

    def test_bracket(self):
        self.assertEqual(parse_inline("@Bold[加粗]", KNOWN), [Inline("Bold", "bracket", "加粗")])

    def test_nested_parens(self):
        self.assertEqual(parse_inline("@Ref(a(b)c)", KNOWN), [Inline("Ref", "paren", "a(b)c")])

    def test_pascal_case_multi_word(self):
        self.assertEqual(parse_inline("@WarningBox", frozenset({"WarningBox"})),
                         [Inline("WarningBox", "bare", None)])

    def test_lowercase_is_not_a_name(self):
        self.assertEqual(parse_inline("@ref", KNOWN), [Text("@ref")])

    def test_unknown_directive_raises(self):
        with self.assertRaises(HamError):
            parse_inline("@Nope", KNOWN)

    def test_preceded_by_alnum_is_literal(self):
        self.assertEqual(parse_inline("a@b.com", KNOWN), [Text("a@b.com")])

    def test_unclosed_raises(self):
        with self.assertRaises(HamError):
            parse_inline("@Ref(oops", KNOWN)

    def test_escaped_at_is_literal(self):
        self.assertEqual(parse_inline("\\@Note", KNOWN), [Text("@Note")])

    def test_text_and_inline_mix(self):
        self.assertEqual(len(parse_inline("见 @Ref(a) 与 @Note", KNOWN)), 4)


class BoldTest(unittest.TestCase):
    def test_simple(self):
        self.assertEqual(parse_inline("**b**", KNOWN), [Bold([Text("b")])])

    def test_midword(self):
        self.assertEqual(
            parse_inline("a**b**c", KNOWN),
            [Text("a"), Bold([Text("b")]), Text("c")],
        )

    def test_power_operator_is_text(self):
        self.assertEqual(parse_inline("2**10", KNOWN), [Text("2**10")])

    def test_four_asterisks_are_text(self):
        self.assertEqual(parse_inline("****", KNOWN), [Text("****")])

    def test_unclosed_is_text(self):
        self.assertEqual(parse_inline("**a", KNOWN), [Text("**a")])

    def test_escaped_is_text(self):
        self.assertEqual(parse_inline("\\*\\*b\\*\\*", KNOWN), [Text("**b**")])

    def test_directive_inside(self):
        got = parse_inline("**a @Ref(x) b**", KNOWN)
        self.assertIsInstance(got[0], Bold)
        self.assertIn(Inline("Ref", "paren", "x"), got[0].children)


class EmphasisTest(unittest.TestCase):
    def test_italic(self):
        self.assertEqual(parse_inline("*斜体*", KNOWN), [Italic([Text("斜体")])])

    def test_bold_italic_triple(self):
        self.assertEqual(
            parse_inline("***粗斜***", KNOWN),
            [Bold([Italic([Text("粗斜")])])],
        )

    def test_strike(self):
        self.assertEqual(parse_inline("~~删~~", KNOWN), [Strike([Text("删")])])

    def test_unpaired_star_is_text(self):
        self.assertEqual(parse_inline("*未闭合", KNOWN), [Text("*未闭合")])

    def test_four_stars_are_text(self):
        self.assertEqual(parse_inline("****", KNOWN), [Text("****")])

    def test_three_stars_alone_are_text(self):
        self.assertEqual(parse_inline("***", KNOWN), [Text("***")])

    def test_multiplication_ambiguity_documented(self):
        # 已知歧义：同一行两次 * 会配对。转义可避免。
        self.assertEqual(len(parse_inline("2*3*4", KNOWN)), 3)
        self.assertEqual(parse_inline("2\\*3\\*4", KNOWN), [Text("2*3*4")])

    def test_underscore_never_emphasises(self):
        self.assertEqual(parse_inline("my_var_name", KNOWN), [Text("my_var_name")])
        self.assertEqual(parse_inline("__init__", KNOWN), [Text("__init__")])

    def test_bold_with_inner_star(self):
        self.assertEqual(parse_inline("**a*b**", KNOWN), [Bold([Text("a*b")])])


class LinkTest(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(parse_inline("[甲](https://a.b)", KNOWN),
                         [Link([Text("甲")], "https://a.b")])

    def test_markup_inside_text(self):
        got = parse_inline("[**粗**](u)", KNOWN)
        self.assertEqual(got, [Link([Bold([Text("粗")])], "u")])

    def test_dest_with_balanced_parens(self):
        self.assertEqual(parse_inline("[a](b(c)d)", KNOWN), [Link([Text("a")], "b(c)d")])

    def test_unclosed_is_literal(self):
        self.assertEqual(parse_inline("[a](b", KNOWN), [Text("[a](b")])

    def test_no_dest_is_literal(self):
        self.assertEqual(parse_inline("[a] b", KNOWN), [Text("[a] b")])

    def test_image(self):
        self.assertEqual(parse_inline("![图](x.png)", KNOWN), [Image("图", "x.png")])

    def test_javascript_rejected(self):
        with self.assertRaises(HamError):
            parse_inline("[x](javascript:alert(1))", KNOWN)

    def test_data_rejected(self):
        with self.assertRaises(HamError):
            parse_inline("[x](data:text/html,hi)", KNOWN)

    def test_directive_still_works(self):
        got = parse_inline("@Ref[x] 与 [a](b)", frozenset({"Ref"}))
        self.assertEqual(len(got), 3)
        self.assertIsInstance(got[2], Link)


class RubyTest(unittest.TestCase):
    """`[base]{ruby}` —— 注音。与 `[text](url)` 同构：圆括号是去处，花括号是注音。"""

    def test_basic(self):
        self.assertEqual(parse_inline("[漢字]{かんじ}", KNOWN), [Ruby("漢字", "かんじ")])

    def test_surrounded_by_text(self):
        self.assertEqual(parse_inline("この[漢字]{かんじ}を読む", KNOWN),
                         [Text("この"), Ruby("漢字", "かんじ"), Text("を読む")])

    def test_group_and_mono(self):
        # 熟字訓整组注音 vs 逐字注音：靠写法区分，不靠语法
        self.assertEqual(parse_inline("[大人]{おとな}", KNOWN), [Ruby("大人", "おとな")])
        self.assertEqual(parse_inline("[東]{とう}[京]{きょう}", KNOWN),
                         [Ruby("東", "とう"), Ruby("京", "きょう")])

    def test_base_is_literal(self):
        # base 不解析行内，与图片替代文字同一条判例
        self.assertEqual(parse_inline("[**a**]{b}", KNOWN), [Ruby("**a**", "b")])

    def test_pinyin(self):
        self.assertEqual(parse_inline("[汉]{hàn}字", KNOWN), [Ruby("汉", "hàn"), Text("字")])

    def test_brace_after_bracket_is_ruby_not_link(self):
        self.assertEqual(parse_inline("[a]{b}", KNOWN), [Ruby("a", "b")])

    def test_empty_base_rejected(self):
        with self.assertRaises(HamError):
            parse_inline("[]{b}", KNOWN)

    def test_empty_reading_rejected(self):
        with self.assertRaises(HamError):
            parse_inline("[a]{}", KNOWN)

    def test_unclosed_brace_rejected(self):
        with self.assertRaises(HamError):
            parse_inline("[a]{b", KNOWN)

    def test_escaped_bracket_is_literal(self):
        # 反斜杠转义优先：\[ 不再是 [，整段退回字面
        self.assertEqual(parse_inline("\\[a]{b}", KNOWN), [Text("[a]{b}")])

    def test_link_attribute_still_rejected(self):
        with self.assertRaises(HamError):
            parse_inline("[a](b){width=50%}", KNOWN)


class ImageWidthTest(unittest.TestCase):
    def test_percent_width(self):
        got = parse_inline("![a](b.png){width=50%}", KNOWN)
        self.assertEqual((got[0].dest, got[0].width), ("b.png", 50))

    def test_no_attrs(self):
        self.assertIsNone(parse_inline("![a](b.png)", KNOWN)[0].width)

    def test_bounds(self):
        self.assertEqual(parse_inline("![a](b){width=1%}", KNOWN)[0].width, 1)
        self.assertEqual(parse_inline("![a](b){width=100%}", KNOWN)[0].width, 100)

    def test_rejections(self):
        for src in ("![a](b){width=0%}", "![a](b){width=101%}", "![a](b){width=50}",
                    "![a](b){width=5.5%}", "![a](b){height=50%}", "![a](b){}",
                    "![a](b){width=050%}", "![a](b){width=50%"):
            with self.assertRaises(HamError, msg=src):
                parse_inline(src, KNOWN)

    def test_percent_is_the_point(self):
        # 绝对单位会让同一份文档在不同介质上失控
        with self.assertRaises(HamError) as ctx:
            parse_inline("![a](b){width=160px}", KNOWN)
        self.assertIn("%", str(ctx.exception))

    def test_link_attrs_rejected(self):
        with self.assertRaises(HamError):
            parse_inline("[x](b){width=50%}", KNOWN)


class DestTest(unittest.TestCase):
    def test_relative_paths_pass(self):
        for dest in ("images/x.png", "./a.png", "../shared/a.png", "a/b/c.png",
                     "https://e.com/a.png", "#sec", "my file.png"):
            got = parse_inline(f"![a]({dest})", KNOWN)
            self.assertEqual(got[0].dest, dest, dest)

    def test_absolute_path_rejected(self):
        with self.assertRaises(HamError) as ctx:
            parse_inline("![a](/abs/x.png)", KNOWN)
        self.assertIn("绝对路径", str(ctx.exception))

    def test_file_scheme_rejected(self):
        with self.assertRaises(HamError) as ctx:
            parse_inline("![a](file:///etc/hosts)", KNOWN)
        self.assertIn("不安全的链接目标", str(ctx.exception))

    def test_backslash_rejected_with_fix(self):
        with self.assertRaises(HamError) as ctx:
            parse_inline("![a](images\\x.png)", KNOWN)
        msg = str(ctx.exception)
        self.assertIn("反斜杠", msg)
        self.assertIn("images/x.png", msg)      # 给出改写建议

    def test_link_target_checked_too(self):
        with self.assertRaises(HamError):
            parse_inline("[x](/abs)", KNOWN)


class TableTest(unittest.TestCase):
    def test_basic(self):
        got = parse_blocks(split_lines("| a | b |\n| --- | --- |\n| 1 | 2 |"))
        self.assertEqual(got, [Table([None, None], ["a", "b"], [["1", "2"]])])

    def test_alignment(self):
        got = parse_blocks(split_lines("| a | b | c |\n| :--- | :---: | ---: |"))
        self.assertEqual(got[0].aligns, ["left", "center", "right"])

    def test_escaped_pipe(self):
        got = parse_blocks(split_lines("| a |\n| --- |\n| x \\| y |"))
        self.assertEqual(got[0].rows[0][0], "x \\| y")

    def test_column_mismatch_raises(self):
        with self.assertRaises(HamError):
            parse_blocks(split_lines("| a | b |\n| --- | --- |\n| 1 |"))

    def test_bad_separator_raises(self):
        with self.assertRaises(HamError):
            parse_blocks(split_lines("| a |\n| -- |"))

    def test_single_line_raises(self):
        with self.assertRaises(HamError):
            parse_blocks(split_lines("| a | b |"))

    def test_inside_quote(self):
        got = parse_blocks(split_lines("> | a |\n> | --- |\n> | 1 |"))
        self.assertIsInstance(got[0].body[0], Table)

    def test_trailing_pipe_optional(self):
        got = parse_blocks(split_lines("| a | b\n| --- | ---\n| 1 | 2"))
        self.assertEqual(got[0].header, ["a", "b"])


class TaskListTest(unittest.TestCase):
    def test_unchecked(self):
        got = parse_blocks(split_lines("- [ ] 待办"))
        self.assertEqual(got[0].items[0].task, False)
        self.assertEqual(got[0].items[0].text, "待办")

    def test_checked(self):
        got = parse_blocks(split_lines("- [x] 完成"))
        self.assertEqual(got[0].items[0].task, True)

    def test_uppercase_x(self):
        self.assertTrue(parse_blocks(split_lines("- [X] 完成"))[0].items[0].task)

    def test_not_a_task(self):
        self.assertIsNone(parse_blocks(split_lines("- [q] x"))[0].items[0].task)

    def test_nested_task(self):
        got = parse_blocks(split_lines("- [ ] a\n-- [x] b"))
        self.assertTrue(got[0].items[0].children[0].task)

    def test_ordered_task(self):
        got = parse_blocks(split_lines("1. [x] a"))
        self.assertTrue(got[0].items[0].task)


class QuoteTest(unittest.TestCase):
    def test_single_line(self):
        got = parse_blocks(split_lines("> a"))
        self.assertEqual(got, [Quote([Para(["a"])])])

    def test_consecutive_lines_one_paragraph(self):
        got = parse_blocks(split_lines("> a\n> b"))
        self.assertEqual(got, [Quote([Para(["a", "b"])])])

    def test_nesting(self):
        got = parse_blocks(split_lines("> a\n>> b"))
        self.assertEqual(got[0].body[1], Quote([Para(["b"])]))

    def test_blank_line_ends_quote(self):
        got = parse_blocks(split_lines("> a\n\n> b"))
        self.assertEqual([type(n).__name__ for n in got], ["Quote", "Blank", "Quote"])

    def test_contains_list(self):
        got = parse_blocks(split_lines("> - a\n> - b"))
        self.assertIsInstance(got[0].body[0], List)

    def test_contains_heading(self):
        got = parse_blocks(split_lines("> # T\n> body"))
        self.assertIsInstance(got[0].body[0], Heading)

    def test_contains_code_block(self):
        got = parse_blocks(split_lines("> ```\n> x\n> ```"))
        self.assertIsInstance(got[0].body[0], CodeBlock)


class ListTest(unittest.TestCase):
    def test_unordered(self):
        got = parse_blocks(split_lines("- a\n- b"))
        self.assertEqual(got[0].ordered, False)
        self.assertEqual([i.text for i in got[0].items], ["a", "b"])

    def test_ordered(self):
        got = parse_blocks(split_lines("1. a\n2. b"))
        self.assertEqual(got[0].ordered, True)
        self.assertEqual(len(got[0].items), 2)

    def test_nesting_by_dash_count(self):
        got = parse_blocks(split_lines("- a\n-- b\n- c"))
        self.assertEqual([i.text for i in got[0].items], ["a", "c"])
        self.assertEqual(got[0].items[0].children[0].text, "b")

    def test_three_levels(self):
        got = parse_blocks(split_lines("- a\n-- b\n--- c"))
        self.assertEqual(got[0].items[0].children[0].children[0].text, "c")

    def test_type_switch_makes_new_list(self):
        got = parse_blocks(split_lines("- a\n1. b"))
        self.assertEqual(len(got), 2)
        self.assertFalse(got[0].ordered)
        self.assertTrue(got[1].ordered)

    def test_blank_line_ends_list(self):
        got = parse_blocks(split_lines("- a\n\n- b"))
        self.assertEqual([type(n).__name__ for n in got], ["List", "Blank", "List"])

    def test_continuation(self):
        got = parse_blocks(split_lines("- a\\\n续行"))
        self.assertEqual(got[0].items[0].text, "a续行")

    def test_requires_space_after_dash(self):
        self.assertEqual(parse_blocks(split_lines("-a")), [Para(["-a"])])

    def test_dash_alone_is_text(self):
        self.assertEqual(parse_blocks(split_lines("- ")), [Para(["-"])])

    def test_inline_emphasis_in_item(self):
        got = parse_blocks(split_lines("- **粗** 项"))
        self.assertEqual(len(parse_inline(got[0].items[0].text, KNOWN)), 2)


class CodeSpanTest(unittest.TestCase):
    def test_simple(self):
        self.assertEqual(parse_inline("`code`", KNOWN), [Code("code")])

    def test_content_not_parsed(self):
        self.assertEqual(parse_inline("`2*3*4`", KNOWN), [Code("2*3*4")])

    def test_double_backtick_wraps_backtick(self):
        self.assertEqual(parse_inline("``a`b``", KNOWN), [Code("a`b")])

    def test_one_space_stripped_each_side(self):
        self.assertEqual(parse_inline("` x `", KNOWN), [Code("x")])

    def test_all_space_kept(self):
        self.assertEqual(parse_inline("`  `", KNOWN), [Code("  ")])

    def test_unclosed_is_literal(self):
        self.assertEqual(parse_inline("未闭合 `x", KNOWN), [Text("未闭合 `x")])

    def test_inside_bold(self):
        got = parse_inline("**粗 `a*b` 体**", KNOWN)
        self.assertEqual(got, [Bold([Text("粗 "), Code("a*b"), Text(" 体")])])

    def test_escaped_backtick(self):
        self.assertEqual(parse_inline("\\`x\\`", KNOWN), [Text("`x`")])


class CodeBlockTest(unittest.TestCase):
    def test_basic(self):
        got = parse_blocks(split_lines("```\nx\n```"))
        self.assertEqual(got, [CodeBlock("", ["x"])])

    def test_info_string(self):
        got = parse_blocks(split_lines("```python\nprint(1)\n```"))
        self.assertEqual(got[0].info, "python")

    def test_content_literal(self):
        got = parse_blocks(split_lines("```\n**不是加粗**\n::: 不是围栏\n```"))
        self.assertEqual(got[0].lines, ["**不是加粗**", "::: 不是围栏"])

    def test_blank_lines_kept_verbatim(self):
        got = parse_blocks(split_lines("```\na\n\n\nb\n```"))
        self.assertEqual(got[0].lines, ["a", "", "", "b"])

    def test_tab_allowed_inside(self):
        got = parse_blocks(split_lines("```\n\tx\n```"))
        self.assertEqual(got[0].lines, ["\tx"])

    def test_longer_closing_fence_ok(self):
        got = parse_blocks(split_lines("```\nx\n`````"))
        self.assertEqual(got[0].lines, ["x"])

    def test_shorter_closing_fence_is_content(self):
        got = parse_blocks(split_lines("````\nx\n```\n````"))
        self.assertEqual(got[0].lines, ["x", "```"])

    def test_unclosed_raises(self):
        with self.assertRaises(HamError):
            parse_blocks(split_lines("```\nx"))

    def test_inside_fence(self):
        got = parse_blocks(split_lines("::: Note\n```\n::: 字面\n```\n:::"))
        self.assertEqual(got[0].body[0].lines, ["::: 字面"])

    def test_bad_info_rejected(self):
        with self.assertRaises(HamError):
            parse_blocks(split_lines("```py thon\nx\n```"))


class LineAttrTest(unittest.TestCase):
    def test_center(self):
        self.assertEqual(parse_para(["^Center 居中"]), [LineAttr("Center", "居中")])

    def test_right_and_left(self):
        self.assertEqual(parse_para(["^Right 右"]), [LineAttr("Right", "右")])
        self.assertEqual(parse_para(["^Left 左"]), [LineAttr("Left", "左")])

    def test_leading_space_prevents_attribute(self):
        self.assertEqual(parse_para(["  ^Center x"]), [Line("  ^Center x")])

    def test_midline_caret_is_literal(self):
        self.assertEqual(parse_para(["2^10"]), [Line("2^10")])

    def test_digit_after_caret_is_literal(self):
        self.assertEqual(parse_para(["^2 次方"]), [Line("^2 次方")])

    def test_escaped_caret_is_literal(self):
        got = parse_para(["\\^Center x"])
        self.assertEqual(got, [Line("\\^Center x")])          # 保留转义
        self.assertEqual(parse_inline(got[0].text, KNOWN), [Text("^Center x")])

    def test_unknown_attribute_raises(self):
        with self.assertRaises(HamError):
            parse_para(["^Nope x"])

    def test_unknown_attribute_suggests_case(self):
        with self.assertRaises(HamError) as ctx:
            parse_para(["^CENTER x"])
        self.assertIn("^Center", str(ctx.exception))

    def test_missing_space_raises(self):
        with self.assertRaises(HamError):
            parse_para(["^Center标题"])

    def test_missing_content_raises(self):
        with self.assertRaises(HamError):
            parse_para(["^Center"])

    def test_attribute_survives_folding(self):
        self.assertEqual(parse_para(["^Center 折行\\", "内容"]), [LineAttr("Center", "折行内容")])

    def test_logical_line_split(self):
        self.assertEqual(parse_para(["a", "^Center b"]), [Line("a"), LineAttr("Center", "b")])

    def test_indent_carries_em_value(self):
        self.assertEqual(parse_para(["^Indent=2 缩进"]), [LineAttr("Indent", "缩进", 2)])
        self.assertEqual(parse_para(["^Indent=20 上限"]), [LineAttr("Indent", "上限", 20)])

    def test_size_carries_level(self):
        self.assertEqual(parse_para(["^Size=1 图注"]), [LineAttr("Size", "图注", 1)])
        self.assertEqual(parse_para(["^Size=5 最大"]), [LineAttr("Size", "最大", 5)])

    def test_bad_values_rejected(self):
        # 越界、非整数、前导零、等号缺失、值后缺空格、缺内容、空值——全部报错
        for src in ("^Indent=0 x", "^Indent=21 x", "^Indent=abc", "^Indent=02 x",
                    "^Indent=2abc", "^Indent=2", "^Indent=", "^Indent 2 x",
                    "^Size=0 x", "^Size=6 x", "^Size=abc", "^Size=03 x", "^Size="):
            with self.assertRaises(HamError, msg=src):
                parse_para([src])

    def test_no_arg_attribute_rejects_value(self):
        for src in ("^Center=1 x", "^Right=0 x", "^Left=x"):
            with self.assertRaises(HamError, msg=src):
                parse_para([src])

    def test_bad_name_suggests_case(self):
        with self.assertRaises(HamError) as ctx:
            parse_para(["^INDENT=2 x"])
        self.assertIn("^Indent", str(ctx.exception))

    def test_one_attribute_per_line(self):
        # 形状是 `^Name 内容`，第二个 `^` 属内容，不会被当作属性
        self.assertEqual(parse_para(["^Right ^Center x"]), [LineAttr("Right", "^Center x")])


if __name__ == "__main__":
    unittest.main(verbosity=2)
