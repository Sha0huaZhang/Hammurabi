"""`hamc check` 的参考实现：只做合法性检查，不渲染。

与渲染共用同一套解析器，因此**不可能**出现"check 通过但渲染报错"。
返回 ``Problem`` 列表，空列表表示通过。
"""

from __future__ import annotations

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


def _inline(text: str) -> None:
    parse_inline(text, None)      # 与渲染一致：不校验指令名（§6.5 规则 7）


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


def lint_launcher(raw: bytes, header) -> list[Problem]:
    """检查一份 `.hl`：头部合法 + 正文是合法 Python 3（只编译，不执行）。

    执行副作用是 `.hl` 的全部意义，所以 `check` **MUST NOT** 运行脚本——它只
    回答"这份脚本能否启动"，不回答"它会做什么"。
    """
    problem = syntax_error(raw, header, "<launcher>")
    return [Problem(problem[0], problem[1])] if problem else []


def lint(raw: bytes) -> list[Problem]:
    """检查一份文件。返回 ``Problem`` 列表；空列表 = 通过。"""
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
    _walk(nodes, out)
    return out
