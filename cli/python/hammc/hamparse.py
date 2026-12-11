"""§6 已定语法的参考实现（非规范）。

覆盖：块切分、空行 1:1 保留、::: 围栏（含嵌套与配对校验）、块内折行、
反斜杠通用转义、CJK 续行空格、@ 指令三种形状（含同型括号嵌套）。

输入是**正文**（文件头由 sniff.py 负责）。完整管线：

    header = sniff(raw)
    blocks = parse_blocks(split_lines(split_body(raw, header).decode()))
"""

from __future__ import annotations

import os
import re
import string
from dataclasses import dataclass, field

PUNCT = frozenset(string.punctuation)
ALNUM = frozenset(string.ascii_letters + string.digits)
NAME = r"[A-Z][A-Za-z0-9]*"
FENCE_OPEN = re.compile(rf"^(:{{3,}}) ({NAME})$")
FENCE_CLOSE = re.compile(r"^(:{3,})$")
FENCE_HEAD = re.compile(r"^(:{3,})(.*)$", re.S)
FULL_NAME = re.compile(rf"{NAME}\Z")
NAME_AT = re.compile(NAME)
HEADING = re.compile(r"^(#{1,6}) (.*)$")
CODE_FENCE = re.compile(r"^(`{3,})(.*)$")
CODE_INFO = re.compile(r"[A-Za-z0-9+.#_-]*")
QUOTE_LINE = re.compile(r"^> ?(.*)$")
UL_ITEM = re.compile(r"^(-{1,6}) (\S.*)$")
OL_ITEM = re.compile(r"^(\d{1,9})\. (\S.*)$")
TASK = re.compile(r"^\[([ xX])\] (.*)$")
TABLE_SEP_CELL = re.compile(r"^(:?)-{3,}(:?)$")
# `{width=50%}`：`{` 必须紧跟 `)`（§6.2 预留），值只允许整数百分比。
IMG_WIDTH = re.compile(r"^width=([0-9]{1,3})%$")

BAD_SCHEME = re.compile(r"^\s*(javascript|data|vbscript|file)\s*:", re.I)

# 1.0 定义的行级属性名（§6.6 第 7 条）
# 无参数属性：`^Name 内容`（空格分隔）
NO_ARG_ATTRS = frozenset({"Center", "Right", "Left", "Caption"})
# 有参数属性：`^Name=值 内容`（等号分隔）
ARG_ATTRS = frozenset({"Indent", "Size"})
LINE_ATTRS = NO_ARG_ATTRS | ARG_ATTRS

# 有参数属性的取值范围：(下限, 上限, 单位说明)
ATTR_LIMITS = {
    "Indent": (1, 20, "em"),    # 超过 20 em 必然是笔误
    "Size": (1, 5, "级"),       # 3 = 正文字号
}
BODY_SIZE = 3                   # 正文字号对应的级；`^Size=3` 等价于不写


from apppaths import data_dir
from i18n import T, lang, set_lang  # noqa: F401（供外部按需切换）


# 1.0 登记的块名（§6.4）。名字表达语义，不表达视觉。
#   Rule 是唯一允许空体的名字；其余块内容按普通正文解析。
BLOCK_NAMES = frozenset({
    "Note",      # 附注：可跳过，不影响主线
    "Warning",   # 警告：跳过会出错
    "Tip",       # 技巧：可跳过，但能更快
    "Rule",      # 分隔：无内容的一条线
    "Aside",     # 旁注：偏题的插话
    "Epigraph",  # 题词
    "Figure",    # 图：块内一张/多张图 + 一条 ^Caption 图注，自动编号
})


_CUR_LINE = [0]


class HamError(Exception):
    """带位置的错误。`line` 取自 _CUR_LINE —— 由解析循环在每行开头设置，
    因此所有 raise 站点无需改动就能带上行号（0 表示未知）。"""

    def __init__(self, message: str):
        self.message = message
        self.line = _CUR_LINE[0]
        super().__init__(message)


@dataclass
class Blank:
    count: int


@dataclass
class Text:
    value: str


@dataclass
class Bold:
    children: list


@dataclass
class Italic:
    children: list


@dataclass
class Strike:
    children: list


@dataclass
class Inline:
    name: str
    kind: str
    arg: str | None


@dataclass
class Code:
    text: str


@dataclass
class Link:
    children: list
    dest: str


@dataclass
class Image:
    alt: str
    dest: str
    width: int | None = None    # 百分比宽度，1–100；None = 原尺寸


@dataclass
class Ruby:
    """注音：`[漢字]{かんじ}`。base 不解析行内，`ruby` 是字面文本。"""

    base: str
    ruby: str


@dataclass
class Table:
    aligns: list
    header: list
    rows: list
    line: int = field(default=0, compare=False)   # 仅用于报错定位


@dataclass
class ListItem:
    text: str
    children: list = field(default_factory=list)
    task: bool | None = None


@dataclass
class List:
    ordered: bool
    items: list = field(default_factory=list)
    line: int = field(default=0, compare=False)   # 仅用于报错定位


@dataclass
class Quote:
    body: list = field(default_factory=list)


@dataclass
class CodeBlock:
    info: str
    lines: list[str]
    line: int = field(default=0, compare=False)   # 仅用于报错定位


@dataclass
class Para:
    lines: list[str] = field(default_factory=list)
    line: int = field(default=0, compare=False)   # 仅用于报错定位


@dataclass
class Heading:
    level: int
    text: str
    attr: "LineAttr | None" = None
    line: int = field(default=0, compare=False)   # 仅用于报错定位


@dataclass
class Line:
    text: str


@dataclass
class LineAttr:
    name: str
    content: str
    value: int | None = None    # 仅 Indent/Size 使用：Indent=N em，Size=N 级


@dataclass
class Fence:
    name: str
    cols: int
    body: list = field(default_factory=list)
    caption: str | None = None   # 仅 Figure：来自块内那条 ^Caption
    line: int = field(default=0, compare=False)   # 仅用于报错定位



# 允许出现在正文中的空白：只有这两种。
#   U+0020 半角空格 —— 用于 ASCII 对齐与英文
#   U+3000 全角空格 —— CJK 缩进，正好 1em
# 其余"有宽度但看不见"的空格一律拒绝：它们与行尾空白同病——
# 作者无法分辨自己敲的是哪一种，渲染结果却不同（§6.3）。
BANNED_SPACES = {
    0x00A0: "不换行空格 U+00A0",
    0x1680: "Ogham 空格 U+1680",
    0x2028: "行分隔符 U+2028",
    0x2029: "段分隔符 U+2029",
    0x202F: "窄不换行空格 U+202F",
    0x205F: "中等数学空格 U+205F",
    0xFEFF: "零宽不换行空格 U+FEFF（只允许出现在文件开头）",
}
for _cp in range(0x2000, 0x200B):
    BANNED_SPACES[_cp] = f"Unicode 空格 U+{_cp:04X}"


def _check_spaces(line: str) -> None:
    for ch in line:
        cp = ord(ch)
        if cp == 0x09:
            raise HamError(T(f"正文中不允许 TAB（§6.3 空白与缩进第 5 条）；代码块内除外", "TAB is not allowed in body text (§6.3 rule 5); code blocks excepted"))
        if cp in BANNED_SPACES:
            raise HamError(
                f"不允许的空白字符：{BANNED_SPACES[cp]}；"
                "正文只接受普通空格 U+0020 与全角空格 U+3000（§6.3）")


def split_lines(raw: str) -> list[str]:
    """按 LF 切行，容忍 CRLF，strip 行尾空白（§6.3 已定第 2 条）。"""
    lines = raw.split("\n")
    if lines and lines[-1] == "":
        lines.pop()  # 文件末尾的换行不构成一条空行
    out = []
    for line in lines:
        if line.endswith("\r"):
            line = line[:-1]
        out.append(line.rstrip(" "))
    return out


def _fence_head_error(ln: str, known_blocks) -> HamError:
    """开栏行不合法时，给出精确原因（而非笼统的"缺空格"）。"""
    m = FENCE_HEAD.match(ln)
    rest = m.group(2) if m else ""
    if not rest.startswith(" "):
        return HamError(T(f"::: 之后必须恰好一个空格再接块名", "::: must be followed by exactly one space, then the block name"))
    name = rest[1:]
    if not name:
        return HamError(T(f"::: 之后缺少块名", "::: is missing the block name"))
    if " " in name or "\t" in name:
        return HamError(T(f"块名之后不能再接内容（附加参数暂未支持）：{name}", f"nothing may follow the block name (arguments are not supported yet): {name}"))
    if not FULL_NAME.match(name):
        hint = _suggest(name, known_blocks, sigil="::: ")
        if name[:1].islower() or hint:
            return HamError(T(f"块名必须 PascalCase：{name}{hint}", f"block name must be PascalCase: {name}{hint}"))
        return HamError(T(f"非法块名：{name}（仅允许 ASCII 字母与数字，且首字母大写）", f"invalid block name: {name} (ASCII letters and digits only, starting uppercase)"))
    return HamError(T(f"未知块名 {name}{_suggest(name, known_blocks, sigil='::: ')}",
                      f"unknown block name {name}{_suggest(name, known_blocks, sigil='::: ')}"))


def _split_cells(line: str) -> list[str]:
    """按未转义的 `|` 切分表格行；行首 `|` 必须存在，行尾 `|` 可选。"""
    body = line[1:] if line.startswith("|") else line
    cells, cur, i = [], "", 0
    while i < len(body):
        if body[i] == "\\" and i + 1 < len(body):
            cur += body[i:i + 2]
            i += 2
            continue
        if body[i] == "|":
            cells.append(cur.strip(" "))
            cur = ""
            i += 1
            continue
        cur += body[i]
        i += 1
    if cur.strip(" ") != "":
        cells.append(cur.strip(" "))
    return cells


def _parse_table(lines: list[str], line: int = 0) -> Table:
    header = _split_cells(lines[0])
    seps = _split_cells(lines[1])
    if len(seps) != len(header):
        raise HamError(
            T(f"表格分隔行的列数（{len(seps)}）与表头（{len(header)}）不一致",
              f"table delimiter row has {len(seps)} columns but the header has {len(header)}"))
    aligns = []
    for cell in seps:
        m = TABLE_SEP_CELL.match(cell)
        if not m:
            raise HamError(T(f"表格分隔行不合法：{cell}（应为 --- / :--- / :---: / ---:）", f"invalid table delimiter row: {cell} (expected --- / :--- / :---: / ---:)"))
        left, right = bool(m.group(1)), bool(m.group(2))
        aligns.append("center" if left and right else "left" if left
                      else "right" if right else None)
    rows = []
    for row_line in lines[2:]:
        cells = _split_cells(row_line)
        if len(cells) != len(header):
            raise HamError(
                T(f"表格行的列数（{len(cells)}）与表头（{len(header)}）不一致：{row_line}",
                  f"table row has {len(cells)} columns but the header has {len(header)}: {row_line}"))
        rows.append(cells)
    return Table(aligns, header, rows, line=line)


def _flush_quote(buf: list[str], known_blocks, offset: int = 0) -> Quote:
    """引用块：递归解析剥掉一层 `>` 之后的正文，天然支持 `>>` 嵌套。

    `offset` 是该引用块第一行的物理行号减一，用于把内层行号映射回外层。
    """
    return Quote(parse_blocks(buf, known_blocks, _offset=offset))


def _flush_list(items: list[tuple[int, bool, list[str]]], line: int = 0) -> list:
    """把 (层级, 是否有序, 物理行) 序列构建成嵌套 List。"""
    if not items:
        return []
    ordered = items[0][1]
    roots: list[ListItem] = []
    stack: list[tuple[int, list]] = [(0, roots)]
    for level, _, phys in items:
        text = "\n".join(join_lines(phys))
        while len(stack) > 1 and stack[-1][0] >= level:
            stack.pop()
        task = None
        mt = TASK.match(text)
        if mt:
            task = mt.group(1) in "xX"
            text = mt.group(2)
        node = ListItem(text, task=task)
        stack[-1][1].append(node)
        stack.append((level, node.children))
    return [List(ordered, roots, line=line)]


def parse_blocks(lines: list[str], known_blocks: frozenset[str] | None = BLOCK_NAMES,
                 _offset: int = 0) -> list:
    """块切分。空行产出 Blank 节点，数量 1:1 保留（§6.3 第 6 条）。

    ``known_blocks`` 为已登记的块名集合，默认即 1.0 注册表；显式传 None
    关闭校验（仅供探索/实验），与 parse_inline 的 ``known`` 语义一致。
    """
    root: list = []
    stack: list[tuple[int, str, list]] = [(-1, "", root)]
    pending = 0
    # 代码块状态：字面收集，不解析任何标记（§6.10）
    code_cols = 0
    code_info = ""
    code_buf: list[str] = []
    code_target: list | None = None
    # 引用与列表的收集缓冲
    quote_buf: list[str] = []
    quote_line = [0]
    list_items: list[tuple[int, bool, list[str]]] = []
    table_buf: list[str] = []
    table_line = [0]
    list_line = [0]

    def flush_blocks(target: list) -> None:
        nonlocal quote_buf, list_items, table_buf
        if table_buf:
            if len(table_buf) < 2:
                raise HamError(T(f"表格至少需要两行：表头与分隔行", "a table needs at least two rows: header and delimiter"))
            target.append(_parse_table(table_buf, table_line[0]))
            table_buf = []
        if quote_buf:
            target.append(_flush_quote(quote_buf, known_blocks, quote_line[0] - 1))
            quote_buf = []
        if list_items:
            target.extend(_flush_list(list_items, list_line[0]))
            list_items = []

    for _idx, ln in enumerate(lines, 1):
        _CUR_LINE[0] = _offset + _idx
        if code_target is not None:
            mc = CODE_FENCE.match(ln)
            if mc and len(mc.group(1)) >= code_cols and mc.group(2) == "":
                code_target.append(CodeBlock(code_info, code_buf, line=_CUR_LINE[0]))
                code_target = None
                code_buf = []
            else:
                code_buf.append(ln)
            continue

        if ln == "":
            flush_blocks(stack[-1][2])
            pending += 1
            continue
        target = stack[-1][2]
        if pending:
            target.append(Blank(pending))
            pending = 0

        mcode = CODE_FENCE.match(ln)
        if mcode:
            info = mcode.group(2)
            if info and not CODE_INFO.fullmatch(info):
                raise HamError(T(f"代码块信息串非法：{info!r}（仅允许字母、数字与 + . # _ -）", f"invalid code block info string: {info!r} (letters, digits and + . # _ - only)"))
            code_cols = len(mcode.group(1))
            code_info = info
            code_buf = []
            code_target = target
            continue

        _check_spaces(ln)   # 只在代码块之外检查

        if ln.startswith("|"):
            if list_items:
                target.extend(_flush_list(list_items, list_line[0]))
                list_items = []
            if quote_buf:
                target.append(_flush_quote(quote_buf, known_blocks))
                quote_buf = []
            if not table_buf:
                table_line[0] = _CUR_LINE[0]
            table_buf.append(ln)
            continue

        mq = QUOTE_LINE.match(ln)
        if mq:
            if list_items:
                target.extend(_flush_list(list_items, list_line[0]))
                list_items = []
            if not quote_buf:
                quote_line[0] = _CUR_LINE[0]
            quote_buf.append(mq.group(1))
            continue

        mu = UL_ITEM.match(ln)
        mo2 = OL_ITEM.match(ln)
        if mu or mo2:
            if quote_buf:
                target.append(_flush_quote(quote_buf, known_blocks))
                quote_buf = []
            if mu:
                level, ordered, text = len(mu.group(1)), False, mu.group(2)
            else:
                level, ordered, text = 1, True, mo2.group(2)
            # 有序/无序切换时另起一表
            if list_items and list_items[0][1] != ordered:
                target.extend(_flush_list(list_items, list_line[0]))
                list_items = []
            if not list_items:
                list_line[0] = _CUR_LINE[0]
            list_items.append((level, ordered, [text]))
            continue

        # 列表项的续行（上一项以奇数个反斜杠结尾）
        if list_items:
            last_phys = list_items[-1][2]
            n = len(last_phys[-1]) - len(last_phys[-1].rstrip("\\"))
            if n % 2 == 1:
                last_phys.append(ln)
                continue

        flush_blocks(target)

        mo = FENCE_OPEN.match(ln)
        if mo:
            name = mo.group(2)
            if known_blocks is not None and name not in known_blocks:
                raise HamError(T(f"未知块名 {name}{_suggest(name, known_blocks, sigil='::: ')}",
                             f"unknown block name {name}{_suggest(name, known_blocks, sigil='::: ')}"))
            node = Fence(name, len(mo.group(1)), line=_CUR_LINE[0])
            target.append(node)
            stack.append((node.cols, node.name, node.body))
            continue
        mc = FENCE_CLOSE.match(ln)
        if mc:
            cols = len(mc.group(1))
            if len(stack) == 1:
                raise HamError(T(f"孤立的闭栏", "unmatched closing fence"))
            if cols != stack[-1][0]:
                raise HamError(T(f"闭栏冒号数 {cols} 与开栏 {stack[-1][0]} 不匹配", f"closing fence has {cols} colons but the opening one has {stack[-1][0]}"))
            if stack[-1][1] == "Rule" and stack[-1][2]:
                raise HamError(T(f"::: Rule 不接受内容：它是一条分隔线，内部应为空", "::: Rule takes no content: it is a rule, so the body must be empty"))
            stack.pop()
            continue
        if ln.startswith(":::"):
            raise _fence_head_error(ln, known_blocks)
        mh = HEADING.match(ln)
        if mh:
            content = mh.group(2)
            if not content:
                raise HamError(T(f"标题内容不能为空", "heading text cannot be empty"))
            n = len(ln) - len(ln.rstrip("\\"))
            if n % 2 == 1:
                raise HamError(T(f"标题不能跨行接续", "a heading cannot continue across lines"))
            attr = split_attr(content) if is_attr_start(content) else None
            if attr and attr.name == "Size":
                raise HamError(T(f"标题不能用 ^Size：`#` 的级别已决定字号，二者会冲突", "headings cannot use ^Size: the # level already sets the type size, so the two conflict"))
            text = attr.content if attr else content
            target.append(Heading(len(mh.group(1)), unescape(text), attr, line=_CUR_LINE[0]))
            continue
        if target and isinstance(target[-1], Para):
            target[-1].lines.append(ln)
        else:
            target.append(Para([ln], line=_CUR_LINE[0]))
    flush_blocks(stack[-1][2])
    if code_target is not None:
        raise HamError(T(f"未闭合的代码块", "unclosed code block"))
    if pending:
        # 文件末尾的空行（§6.3 第 6 条例外：渲染器 MAY 裁剪）
        stack[-1][2].append(Blank(pending))
    if len(stack) != 1:
        raise HamError(T(f"未闭合的围栏", "unclosed fence"))
    _extract_captions(root)
    return root


CAPTION_LINE = re.compile(r"^\^Caption(?: (.*))?\Z", re.S)


def _take_caption(fence: "Fence") -> str:
    """从 Figure 的直接体内取出唯一的 `^Caption`，并把该物理行摘掉。"""
    found: list[str] = []
    for node in fence.body:
        if not isinstance(node, Para):
            continue
        keep = []
        for ln in node.lines:
            m = CAPTION_LINE.match(ln)
            if not m:
                keep.append(ln)
                continue
            if ln.endswith("\\") and (len(ln) - len(ln.rstrip("\\"))) % 2 == 1:
                raise HamError(T(f"^Caption 不能折行接续：图注必须写在同一物理行", "^Caption cannot continue across lines: a caption must stay on one physical line"))
            text = m.group(1) or ""
            if not text.strip():
                raise HamError(T(f"^Caption 缺少内容", "^Caption has no content"))
            found.append(text)
        node.lines = keep
    fence.body = [n for n in fence.body
                  if not (isinstance(n, Para) and not n.lines)]
    if not found:
        raise HamError(T(f"::: Figure 缺少 ^Caption：图必须有图注", "::: Figure is missing ^Caption: a figure needs a caption"))
    if len(found) > 1:
        raise HamError(T(f"::: Figure 只能有一条 ^Caption（发现 {len(found)} 条）", f"::: Figure takes exactly one ^Caption (found {len(found)})"))
    return found[0]


def _extract_captions(nodes: list) -> None:
    """校验 `^Caption` 的作用域，并把 Figure 的图注提到块上。

    先取出 Figure 直接体内那条图注（连带摘掉该行），再往下递归——
    因此余下任何 `^Caption` 都在错误的位置。
    """
    for node in nodes:
        if isinstance(node, Fence):
            if node.name == "Figure":
                node.caption = _take_caption(node)
            _extract_captions(node.body)
        elif isinstance(node, Quote):
            _extract_captions(node.body)
        elif isinstance(node, Para):
            for ln in node.lines:
                if CAPTION_LINE.match(ln):
                    raise HamError(T(f"^Caption 只能出现在 ::: Figure 的直接体内", "^Caption may appear only directly inside ::: Figure"))


def unescape(s: str) -> str:
    """`\\` + ASCII 标点 → 该标点。其余保持原样（§6.3 反斜杠通用语义）。"""
    out, i = [], 0
    while i < len(s):
        if s[i] == "\\" and i + 1 < len(s) and s[i + 1] in PUNCT:
            out.append(s[i + 1])
            i += 2
        else:
            out.append(s[i])
            i += 1
    return "".join(out)



def _load_cjk_ranges() -> list[tuple[int, int]]:
    """读 `testdata/cjk-ranges.txt` —— 由 tools/oracle/cjk-ranges.pl 生成。

    **不要手写这张表**：手抄的区间既不完整（曾漏掉 U+2E80–U+2FD5 部首、
    U+32D0–U+33FF 兼容区、全部扩展 B 汉字），又会让两套实现一起错——
    crosscheck 因此抓不到。真理源必须是第三方（Perl 的 Script/Block 属性）。
    """
    path = os.path.join(data_dir(), "testdata", "cjk-ranges.txt")
    ranges: list[tuple[int, int]] = []
    try:
        f = open(path, encoding="utf-8")
    except OSError as e:
        # 冻结包里漏了这个文件时，报清楚是哪个路径——否则 import 阶段直接崩，
        # 用户只看到 "No such file or directory" 和一个 exe 内部临时路径。
        raise RuntimeError(
            f"缺少 CJK 区间表 {path}（打包时 --add-data 漏了？）：{e}") from e
    with f as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            lo, hi = line.split()
            ranges.append((int(lo, 16), int(hi, 16)))
    return ranges


_CJK_RANGES = _load_cjk_ranges()


def _is_cjk(ch: str) -> bool:
    """CJK 字符与全角标点：折行接续时两侧任一是它，就不补空格。

    查表而不是写死区间；表见 testdata/cjk-ranges.txt。二分查找，
    因为表里有 40 个区间且 `join_lines` 会逐字符调用。
    """
    if not ch:
        return False
    o = ord(ch)
    lo, hi = 0, len(_CJK_RANGES) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        a, b = _CJK_RANGES[mid]
        if o < a:
            hi = mid - 1
        elif o > b:
            lo = mid + 1
        else:
            return True
    return False

def join_lines(lines: list[str]) -> list[str]:
    """块内折行，产出逻辑行。

    行尾反斜杠按奇偶规则决定接续（§6.3）；被接续行的行首空白剥离。
    转义**保持原样**，由调用方在识别出行级属性之后再 unescape——
    否则 `\\^` 会被误判成属性行。
    """
    out: list[str] = []
    buf = ""
    joining = False
    prev = ""
    for ln in lines:
        n = len(ln) - len(ln.rstrip("\\"))
        seg = ln[: len(ln) - n] + "\\" * (n // 2)
        if joining:
            seg = seg.lstrip(" ")
            nxt = seg[:1]
            # 仅当两侧都不涉及 CJK 时补空格：英文与标点后接单词都需要，
            # 中文/日文之间不需要。
            if not (_is_cjk(prev) or _is_cjk(nxt)):
                buf += " "
        elif buf or out:
            out.append(buf)
            buf = ""
        buf += seg
        if seg:
            prev = seg[-1]
        joining = n % 2 == 1
    out.append(buf)
    return out


def fold(lines: list[str]) -> str:
    """块内折行，硬换行记为 "\\n"。"""
    return "\n".join(unescape(x) for x in join_lines(lines))


def _near(name: str, pool) -> list[str]:
    """大小写近似匹配，pool 可为 None。"""
    return sorted(k for k in (pool or ()) if k.lower() == name.lower())


def _suggest(name: str, known, sigil: str = "^") -> str:
    near = _near(name, known)
    return f"（是否想写 {sigil}{near[0]}？）" if near else ""


def split_attr(raw: str, known_attrs: frozenset[str] = LINE_ATTRS) -> LineAttr:
    """解析一条行级属性行（§6.6）。段落与标题共用。

    `^` + 名字 + 分界 + 内容。分界取决于名字：
      无参数 → 恰好一个空格：`^Center 内容`
      有参数 → `=` + 整数 + 恰好一个空格：`^Indent=2 内容`
    两种形状都有助于把"参数"与"内容"分开，避免数空格数不清。
    """
    m = NAME_AT.match(raw, 1)
    name = m.group(0)
    i = m.end()
    if name not in known_attrs:
        raise HamError(T(f"未知行级属性 ^{name}{_suggest(name, known_attrs)}", f"unknown line attribute ^{name}{_suggest(name, known_attrs)}"))

    if name in NO_ARG_ATTRS:
        if i < len(raw) and raw[i] == "=":
            raise HamError(T(f"^{name} 不接受值（写 ^{name} 正文）", f"^{name} takes no value (write ^{name} text)"))
        if i >= len(raw):
            raise HamError(T(f"行级属性 ^{name} 缺少内容", f"line attribute ^{name} has no content"))
        if raw[i] != " ":
            raise HamError(T(f"行级属性名后必须恰好一个空格", "a line attribute name must be followed by exactly one space"))
        content = raw[i + 1:]
        if not content:
            raise HamError(T(f"行级属性 ^{name} 缺少内容", f"line attribute ^{name} has no content"))
        return LineAttr(name, content)

    # 有参数属性
    if i >= len(raw) or raw[i] != "=":
        raise HamError(T(f"^{name} 需要值：写 ^{name}=<整数> 正文", f"^{name} needs a value: write ^{name}=<integer> text"))
    j = i + 1
    while j < len(raw) and raw[j] in "0123456789":
        j += 1
    digits = raw[i + 1:j]
    lo, hi, unit = ATTR_LIMITS[name]
    if not digits:
        raise HamError(T(f"^{name}= 之后必须是整数（{lo}–{hi}，单位 {unit}）", f"^{name}= must be followed by an integer ({lo}–{hi})"))
    if len(digits) > 1 and digits[0] == "0":
        raise HamError(T(f"^{name}= 的值不能有前导零：{digits}", f"^{name}= value must not have leading zeros: {digits}"))
    value = int(digits)
    if not lo <= value <= hi:
        raise HamError(T(f"^{name}= 的值 {value} 超出范围（{lo}–{hi}）", f"^{name}= value {value} is out of range ({lo}–{hi})"))
    if j >= len(raw):
        raise HamError(T(f"行级属性 ^{name} 缺少内容", f"line attribute ^{name} has no content"))
    if raw[j] != " ":
        raise HamError(T(f"^{name}= 的值后必须恰好一个空格", f"^{name}= value must be followed by exactly one space"))
    content = raw[j + 1:]
    if not content:
        raise HamError(T(f"行级属性 ^{name} 缺少内容", f"line attribute ^{name} has no content"))
    return LineAttr(name, content, value)


def is_attr_start(s: str) -> bool:
    """`^` + ASCII 大写字母 = 属性意图（§6.6 第 3 条），不静默降级。"""
    return len(s) > 1 and s[0] == "^" and s[1] in string.ascii_uppercase


def parse_para(lines: list[str], known_attrs: frozenset[str] = LINE_ATTRS) -> list:
    """把段落切成逻辑行，并识别行级属性 `^Name 内容`（§6.6）。

    行首 `^` + 大写字母 **必须** 是合法属性行；缺空格、缺内容、名字未知
    一律报错，不降级为普通文本。

    返回节点的文本**保留转义**，由行内解析（parse_inline）统一处理，
    否则 `\\*\\*` 会在此处还原成 `**` 而被误判为加粗。
    """
    out: list = []
    for raw in join_lines(lines):
        if is_attr_start(raw):
            out.append(split_attr(raw, known_attrs))
        else:
            out.append(Line(raw))
    return out


def _match(s: str, start: int, open_ch: str, close_ch: str) -> int:
    """返回与 s[start] 配对的闭括号下标；不配平返回 -1。转义字符跳过。"""
    depth, i = 0, start
    while i < len(s):
        if s[i] == "\\" and i + 1 < len(s):
            i += 2
            continue
        if s[i] == open_ch:
            depth += 1
        elif s[i] == close_ch:
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _parse_img_attrs(body: str) -> int:
    """解析图片属性列表 `width=50%`（§6.12）。1.0 只定义 width。"""
    text = body.strip()
    if not text:
        raise HamError(T("图片属性列表为空：写 {width=50%} 或整个省略", "empty image attribute list: write {width=50%} or omit it entirely"))
    if "=" not in text:
        raise HamError(T(f"图片属性必须是 key=value 形式：{{{text}}}", f"image attributes must be key=value: {{{text}}}"))
    key = text.split("=", 1)[0].strip()
    if key != "width":
        raise HamError(T(f"1.0 只支持 width 属性，不认识 {key}", f"1.0 supports only the width attribute, not {key}"))
    if not text.endswith("%"):
        raise HamError(
            T("图片宽度必须以 % 结尾：只允许百分比，px/pt 在不同介质上无意义",
              "image width must end with %: percentages only — px/pt mean nothing across media"))
    m = IMG_WIDTH.match(text)
    if not m:
        raise HamError(T(f"图片宽度必须是 1–100 的整数百分比：{{{text}}}", f"image width must be an integer percentage 1–100: {{{text}}}"))
    if len(m.group(1)) > 1 and m.group(1).startswith("0"):
        raise HamError(T(f"图片宽度不能有前导零：{{{text}}}", f"image width must not have leading zeros: {{{text}}}"))
    value = int(m.group(1))
    if value < 1:
        raise HamError(T(f"图片宽度 {value}% 超出范围（1–100）", f"image width {value}% is out of range (1–100)"))
    if value > 100:
        raise HamError(T(f"图片宽度 {value}% 超出范围：图不应比版心更宽（最大 100%）", f"image width {value}% is out of range: an image cannot be wider than the column (max 100%)"))
    return value


def _check_dest(dest: str) -> str:
    """拒绝危险 scheme 与不可移植的路径；其余原样返回（渲染器负责属性转义）。

    三类必须静态拦下——它们的失败都是**静默**的：换台机器打开，图片就是
    不显示，没有任何报错。能静态判定的错误不该留给运行时（§6.12）。
    """
    if BAD_SCHEME.match(dest):
        raise HamError(
            T(f"不安全的链接目标：{dest}（禁止 javascript:/data:/vbscript:/file:）",
              f"unsafe link target: {dest} (javascript:/data:/vbscript:/file: are forbidden)"))
    probe = dest.strip()
    if probe.startswith("/"):
        raise HamError(
            T(f"链接目标不允许绝对路径：{dest}（文档要能换机器打开，请写相对路径）",
              f"link target must not be absolute: {dest} (the document must open on other machines — use a relative path)"))
    if "\\" in probe:
        raise HamError(
            T(f"链接目标不允许反斜杠：{dest}（URL 只认 /，请改写为 '"
              + probe.replace("\\", "/") + "'）",
              f"link target must not contain a backslash: {dest} (URLs use / — write '"
              + probe.replace("\\", "/") + "')"))
    return dest


def parse_inline(s: str, known: frozenset[str] | None) -> list:
    """行内：`**粗**` 与 `@` 指令。

    `known` 为 None 时不校验指令名（供预览/检查工具使用）。
    """
    nodes: list = []
    buf: list[str] = []
    i = 0
    while i < len(s):
        if s[i] == "\\" and i + 1 < len(s) and s[i + 1] in PUNCT:
            buf.append(s[i + 1])
            i += 2
            continue
        if s[i] == "`":
            n = 0
            while i + n < len(s) and s[i + n] == "`":
                n += 1
            run = "`" * n
            j = s.find(run, i + n)
            while j >= 0 and ((j + n < len(s) and s[j + n] == "`")):
                j = s.find(run, j + n)
            if j > i + n:
                if buf:
                    nodes.append(Text("".join(buf)))
                    buf = []
                content = s[i + n:j]
                if (len(content) > 1 and content[0] == " " and content[-1] == " "
                        and content.strip(" ")):
                    content = content[1:-1]
                nodes.append(Code(content))
                i = j + n
                continue

        if s.startswith("***", i):
            j = s.find("***", i + 3)
            if j > i + 3:
                if buf:
                    nodes.append(Text("".join(buf)))
                    buf = []
                nodes.append(Bold([Italic(parse_inline(s[i + 3:j], known))]))
                i = j + 3
                continue
        if s.startswith("**", i):
            j = s.find("**", i + 2)
            if j > i + 2:
                if buf:
                    nodes.append(Text("".join(buf)))
                    buf = []
                nodes.append(Bold(parse_inline(s[i + 2:j], known)))
                i = j + 2
                continue
        if s.startswith("~~", i):
            j = s.find("~~", i + 2)
            if j > i + 2:
                if buf:
                    nodes.append(Text("".join(buf)))
                    buf = []
                nodes.append(Strike(parse_inline(s[i + 2:j], known)))
                i = j + 2
                continue
        if s[i] == "*":
            j = s.find("*", i + 1)
            if j > i + 1:
                if buf:
                    nodes.append(Text("".join(buf)))
                    buf = []
                nodes.append(Italic(parse_inline(s[i + 1:j], known)))
                i = j + 1
                continue
        if s.startswith("![", i):
            close = _match(s, i + 1, "[", "]")
            if close > 0 and close + 1 < len(s) and s[close + 1] == "(":
                end = _match(s, close + 1, "(", ")")
                if end > 0:
                    dest = s[close + 2:end]
                    if buf:
                        nodes.append(Text("".join(buf)))
                        buf = []
                    alt = s[i + 2:close]
                    nxt = end + 1
                    width = None
                    if nxt < len(s) and s[nxt] == "{":
                        brace = s.find("}", nxt)
                        if brace < 0:
                            raise HamError(T("图片属性列表缺少 }", "image attribute list is missing }"))
                        width = _parse_img_attrs(s[nxt + 1:brace])
                        nxt = brace + 1
                    nodes.append(Image(alt, _check_dest(dest), width))
                    i = nxt
                    continue

        if s[i] == "[":
            close = _match(s, i, "[", "]")
            # `[base]{ruby}`：与 `[text](url)` 同构——圆括号是去处，花括号是注音
            if close > 0 and close + 1 < len(s) and s[close + 1] == "{":
                brace = s.find("}", close + 2)
                if brace < 0:
                    raise HamError(T("注音缺少 }", "ruby is missing }"))
                base, ruby = s[i + 1:close], s[close + 2:brace]
                if not base:
                    raise HamError(T("注音缺少基础文本（[ ] 内为空）",
                                     "ruby has no base text ([] is empty)"))
                if not ruby:
                    raise HamError(T("注音缺少读音（{ } 内为空）",
                                     "ruby has no reading ({} is empty)"))
                if buf:
                    nodes.append(Text("".join(buf)))
                    buf = []
                nodes.append(Ruby(base, ruby))
                i = brace + 1
                continue
            if close > 0 and close + 1 < len(s) and s[close + 1] == "(":
                end = _match(s, close + 1, "(", ")")
                if end > 0:
                    dest = s[close + 2:end]
                    if buf:
                        nodes.append(Text("".join(buf)))
                        buf = []
                    if end + 1 < len(s) and s[end + 1] == "{":
                        raise HamError(T("1.0 不支持链接的属性列表", "1.0 has no link attribute lists"))
                    nodes.append(Link(parse_inline(s[i + 1:close], known),
                                      _check_dest(dest)))
                    i = end + 1
                    continue

        if s[i] == "@" and (i == 0 or s[i - 1] not in ALNUM):
            m = NAME_AT.match(s, i + 1)
            if m:
                name, j = m.group(0), m.end()
                kind, arg = "bare", None
                if j < len(s) and s[j] in "([":
                    opener = s[j]
                    closer = ")" if opener == "(" else "]"
                    depth, k = 0, j
                    while k < len(s):
                        if s[k] == opener:
                            depth += 1
                        elif s[k] == closer:
                            depth -= 1
                            if depth == 0:
                                break
                        k += 1
                    if k >= len(s):
                        raise HamError(T(f"未闭合的 @{name}", f"unclosed @{name}"))
                    arg = s[j + 1 : k]
                    kind = "paren" if opener == "(" else "bracket"
                    j = k + 1
                if known is not None and name not in known:
                    raise HamError(T(f"未知指令 @{name}", f"unknown directive @{name}"))
                if buf:
                    nodes.append(Text("".join(buf)))
                    buf = []
                nodes.append(Inline(name, kind, arg))
                i = j
                continue
        buf.append(s[i])
        i += 1
    if buf:
        nodes.append(Text("".join(buf)))
    return nodes
