"""`hamc check` 的参考实现：只做合法性检查，不渲染。

与渲染共用同一套解析器，因此**不可能**出现"check 通过但渲染报错"。
返回 [(行号, 消息)]，空列表表示通过。
"""

from __future__ import annotations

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
from sniff import ensure_supported, sniff, split_body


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
            out.append((e.line or getattr(n, "line", 0), e.message))


def lint(raw: bytes) -> list[tuple[int, str]]:
    """检查一份文件。返回 [(行号, 消息)]；空列表 = 通过。"""
    try:
        header = sniff(raw)
        if header is None:
            return [(0, T("不是 .ham 文件（缺少 %!HAM 文件头）",
                          "not a .ham file (missing %!HAM header)"))]
        ensure_supported(header)
        text = split_body(raw, header).decode("utf-8")
        # 正文行号是相对的；换算成**文件**行号（shebang 与文件头占掉若干行）
        offset = raw[:header.body_offset].count(b"\n")
    except HamError as e:
        return [(getattr(e, "line", 0), str(e))]
    except UnicodeDecodeError:
        return [(0, T("正文不是合法 UTF-8", "body text is not valid UTF-8"))]
    except Exception as e:                      # UnsupportedVersionError / HeaderError
        return [(0, str(e))]

    try:
        nodes = parse_blocks(split_lines(text), BLOCK_NAMES, _offset=offset)
    except HamError as e:
        return [(e.line, e.message)]

    out: list[tuple[int, str]] = []
    _walk(nodes, out)
    return out
