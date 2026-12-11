"""`hamc check` 的参考实现：只做合法性检查，不渲染。

与渲染共用同一套解析器，因此**不可能**出现"check 通过但渲染报错"。
返回 ``Problem`` 列表，空列表表示通过。
"""

from __future__ import annotations

import re
from typing import NamedTuple

import hamparse
from hamparse import (
    BLOCK_NAMES,
    CodeBlock,
    Fence,
    HamError,
    Heading,
    Line,
    Para,
    Table,
    T,
    parse_blocks,
    parse_inline,
    parse_para,
    split_lines,
)
from i18n import T  # noqa: F401（重新导出，供调用方保持单一文案来源）
from launcher import syntax_error
from sniff import ensure_supported, sniff, split_body


class Problem(NamedTuple):
    """一条检查结果。`exit_code` 随问题类型走，**不靠匹配文案**判定
    ——否则换成另一种语言的消息就失效。"""

    line: int
    message: str
    exit_code: int = 1
    severity: str = "error"          # "warning" 只提示，不影响退出码


_IMAGES: list = []                # [(目标, 行号)]


def _collect_images(nodes) -> None:
    """把这一行里的图片挑出来，供 lint 做存在性检查（§6.12 资源路径）。

    遍历到指令/强调的内部：`@Bold[![a](b)]` 里的图片同样要查。
    """
    for n in nodes:
        if isinstance(n, hamparse.Image):
            _IMAGES.append((n.dest, hamparse._CUR_LINE[0]))
            continue
        children = getattr(n, "children", None)
        if children:
            _collect_images(children)
            continue
        if isinstance(n, hamparse.Inline) and n.kind == "bracket" and n.arg:
            _collect_images(parse_inline(n.arg, None))


def _inline(text: str) -> None:
    nodes = parse_inline(text, None)   # 与渲染一致：不校验指令名（§6.5 规则 7）
    _collect_images(nodes)


def _walk_list(items, out: list) -> None:
    for item in items:
        _inline(item.text)
        _walk_list(item.children, out)


def _walk(nodes, out: list) -> None:
    for n in nodes:
        try:
            hamparse._CUR_LINE[0] = getattr(n, "line", 0)
            if isinstance(n, Para):
                for part in parse_para(n.lines):
                    _inline(part.text if isinstance(part, Line) else part.content)
            elif isinstance(n, Heading):
                _inline(n.text)
            elif isinstance(n, Table):
                for cell in n.header:
                    _inline(cell)
                for row in n.rows:
                    for cell in row:
                        _inline(cell)
            elif isinstance(n, Fence):
                if n.caption:
                    _inline(n.caption)
                _walk(n.body, out)
            elif type(n).__name__ == "List":
                _walk_list(n.items, out)
            elif isinstance(n, CodeBlock):
                pass                 # 内容字面，无需检查
            elif type(n).__name__ == "Quote":
                _walk(n.body, out)
        except HamError as e:
            out.append(Problem(e.line or getattr(n, "line", 0), e.message))


# 全角字符与半角语法字符长得像，中文输入法下极易混入。列出者都有一个共同点：
# **只有在 ASCII 形式下才有意义的结构位置**才报，一旦有歧义就不报。
_FW = {
    "#": ("＃", "U+FF03"),
    "@": ("＠", "U+FF20"),
    "^": ("＾", "U+FF3E"),
    ">": ("＞", "U+FF1E"),
    "|": ("｜", "U+FF5C"),
    "!": ("！", "U+FF01"),
    "[": ("［", "U+FF3B"),
    "]": ("］", "U+FF3D"),
    "{": ("｛", "U+FF5B"),
    "}": ("｝", "U+FF5D"),
}

# 行首结构字符：全角形态 + 其后是空白或大写字母（或表格竖线）
_LEAD_RULES = [
    ("#", "标题", "heading", lambda rest: rest[:1] in (" ", "\u3000")),
    ("@", "行内指令", "inline directive", lambda rest: rest[:1].isupper()),
    ("^", "行级属性", "line attribute", lambda rest: rest[:1].isupper()),
    (">", "引用块", "block quote", lambda rest: rest[:1] in (" ", "\u3000")),
    ("|", "表格", "table", lambda rest: True),
]

# `［…］` 紧跟开括号 —— 只可能是链接或注音
_RUBY_OR_LINK = re.compile(r"［[^］\n]*］[（｛(]")


def _twins(text: str, offset: int) -> list[Problem]:
    """找"本该用半角语法字符，却用了全角"的笔误。

    只做高精度判定：触发条件都是**结构性的**——全角字符出现在只有 ASCII 才有
    含义的位置上。普通中文里的全角标点（！？：、（））一律不管。
    """
    out: list[Problem] = []
    in_fence = False
    for n, line in enumerate(text.split("\n"), start=offset + 1):
        if line.lstrip(" \u3000").startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue                   # 代码块内是字面内容，不判

        lead = line.lstrip(" \u3000")
        for half, where_zh, where_en, ok in _LEAD_RULES:
            fw, cp = _FW[half]
            if lead.startswith(fw) and ok(lead[1:]):
                out.append(Problem(n, T(
                    f"疑似笔误：行首这里是{where_zh}，应写半角 {half}（{_cp(half)}），"
                    f"却用了全角 {fw}（{cp}）",
                    f"possible typo: this line starts with {where_en} syntax; "
                    f"expected ASCII {half} ({_cp(half)}) but found full-width {fw} ({cp})")))

        if "！[" in line:
            out.append(Problem(n, T(
                f"疑似笔误：这里是图片或注音语法，应写半角 !（{_cp('!')}），"
                f"却用了全角 ！（{_FW['!'][1]}）",
                f"possible typo: this is image or ruby syntax; expected ASCII ! "
                f"({_cp('!')}) but found full-width ！（{_FW['!'][1]}）")))

        m = _RUBY_OR_LINK.search(line)
        if m:
            out.append(Problem(n, T(
                f"疑似笔误：这里是链接或注音语法，应写半角 [ ]（{_cp('[')} {_cp(']')}），"
                f"却用了全角 ［ ］（{_FW['['][1]} {_FW[']'][1]}）",
                f"possible typo: this is link or ruby syntax; expected ASCII [ ] "
                f"({_cp('[')} {_cp(']')}) but found full-width ［ ］ ({_FW['['][1]} {_FW[']'][1]})")))

        if "｛width=" in line or ("{width=" in line and "％" in line):
            out.append(Problem(n, T(
                f"疑似笔误：图片宽度的花括号要写半角 {{ }}（{_cp('{')} {_cp('}')}），"
                f"百分号也要写半角 %（{_cp('%')}）",
                f"possible typo: image width needs ASCII braces {{ }} ({_cp('{')} {_cp('}')}) "
                f"and an ASCII percent sign % ({_cp('%')})")))
    return out


def _cp(ch: str) -> str:
    return "U+%04X" % ord(ch)


def lint_launcher(raw: bytes, header) -> list[Problem]:
    """检查一份 `.hl`：头部合法 + 正文是合法 Python 3（只编译，不执行）。

    执行副作用是 `.hl` 的全部意义，所以 `check` **MUST NOT** 运行脚本——它只
    回答"这份脚本能否启动"，不回答"它会做什么"。
    """
    problem = syntax_error(raw, header, "<launcher>")
    return [Problem(problem[0], problem[1])] if problem else []


def lint(raw: bytes, path: str = "") -> list[Problem]:
    """检查一份文件。返回 ``Problem`` 列表；空列表 = 通过。

    `path` 给了才会检查图片存在性——没有源文件路径就无从知道相对基准是哪。
    """
    try:
        header = sniff(raw)
        if header is None:
            return [Problem(0, T("不是 .ham 文件（缺少 %!HAM 文件头）",
                                 "not a .ham file (missing %!HAM header)"))]
        ensure_supported(header)
        if header.launcher:
            return lint_launcher(raw, header)
        text = split_body(raw, header).decode("utf-8")
        # 正文行号是相对的；换算成**文件**行号（shebang 与文件头占掉若干行）
        offset = raw[:header.body_offset].count(b"\n")
    except HamError as e:
        return [Problem(getattr(e, "line", 0), str(e), getattr(e, "exit_code", 1))]
    except UnicodeDecodeError:
        return [Problem(0, T("正文不是合法 UTF-8", "body text is not valid UTF-8"))]
    except Exception as e:                      # UnsupportedVersionError / HeaderError
        return [Problem(0, str(e), getattr(e, "exit_code", 1))]

    try:
        nodes = parse_blocks(split_lines(text), BLOCK_NAMES, _offset=offset)
    except HamError as e:
        return [Problem(e.line, e.message)]

    out: list[Problem] = []
    del _IMAGES[:]
    try:
        _walk(nodes, out)
    finally:
        images = list(_IMAGES)
        del _IMAGES[:]
    out.extend(_twins(text, offset))
    if path:
        out.extend(_missing_images(images, path))
    return out


def _missing_images(images: list, path: str) -> list[Problem]:
    """本地图片找不到 → warning（不是 error）。

    为什么只 warning：图可能是构建时才生成的，而 `check` 的职责是"这份源文件
    本身对不对"。但**必须说出来**——图片路径写错的失败最隐蔽：check 通过、
    渲染正常、浏览器里一片空白。
    """
    import os

    base = os.path.dirname(os.path.abspath(path))
    out: list[Problem] = []
    seen: set = set()
    for dest, line in images:
        if not dest or dest.startswith(("#", "//", "/")):
            continue
        if ":" in dest.split("/")[0]:            # https: mailto: data: …
            continue
        if (dest, line) in seen:
            continue
        seen.add((dest, line))
        if not os.path.isfile(os.path.join(base, dest)):
            out.append(Problem(line, T(f"图片不存在：{dest}", f"image not found: {dest}"),
                               severity="warning"))
    return out
