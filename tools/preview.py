#!/usr/bin/env python3
"""最小 HTML 预览（非规范）。把 §6 已定语法的 AST 渲成可看的页面。

用途：本地看排版效果，不是正式渲染器。
    python3 drafts/preview.py examples/golden-flower.zh.zk > drafts/out.html
"""

from __future__ import annotations

import html
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs", "reference"))

from sniff import ensure_supported, sniff, split_body  # noqa: E402
from zkparse import (  # noqa: E402
    Blank,
    Bold,
    Code,
    CodeBlock,
    Fence,
    Heading,
    Image,
    Inline,
    Italic,
    Link,
    LineAttr,
    List,
    ListItem,
    Para,
    Quote,
    Strike,
    Table,
    Text,
    parse_blocks,
    parse_inline,
    parse_para,
    split_lines,
)

CSS = """
:root { color-scheme: light dark; }
html { --indent: 2em; }
body {
  max-width: 34em; margin: 3em auto; padding: 0 1.4em;
  font-family: "Iowan Old Style", "Songti SC", "Noto Serif CJK SC", serif;
  line-height: 1.9; font-size: 17px;
}
h1, h2, h3, h4, h5, h6 {
  text-align: center; font-weight: 600; margin: 0; line-height: 1.4;
}
h1 { font-size: 1.7em; letter-spacing: .04em; }
h2 { font-size: 1.35em; }
h3 { font-size: 1.15em; }
h4, h5, h6 { font-size: 1em; }
.para { white-space: pre-wrap; margin: 0; }
/* 段首缩进只用于正文顶层段落；引用与围栏内不缩进，
   否则框内首行会莫名其妙多出两个字宽。 */
.para { text-indent: var(--indent); }
.para.hard { text-indent: 0; }
blockquote .para, .fence .para { text-indent: 0; }
/* 硬换行构成的同一段里，首行缩进会让各行参差；
   唱词、诗歌这类逐行内容改用 ^Left/^Center 或放进引用。 */

.line { white-space: pre-wrap; }
.blank { height: 1.9em; }
code {
  font-family: ui-monospace, "SF Mono", Menlo, Consolas, monospace;
  font-size: .88em; background: rgba(127,127,127,.16);
  padding: .1em .3em; border-radius: 3px;
}
pre {
  margin: 0; padding: .6em .8em; overflow-x: auto;
  background: rgba(127,127,127,.12); border-radius: 4px;
  white-space: pre; tab-size: 4;
}
pre code { background: none; padding: 0; font-size: .85em; line-height: 1.55; }
.align-center { text-align: center; }
.align-right { text-align: right; }
.align-left { text-align: left; }
ul, ol { margin: 0; padding-left: 1.6em; }
li.task { list-style: none; margin-left: -1.2em; }
li.task > input { margin-right: .4em; vertical-align: baseline; }
table { border-collapse: collapse; margin: 0; font-size: .95em; }
th, td { border: 1px solid rgba(127,127,127,.35); padding: .3em .7em; }
th { font-weight: 600; background: rgba(127,127,127,.1); }
a { color: inherit; text-decoration: underline; text-underline-offset: 2px; }
img { max-width: 100%; }
li { white-space: pre-wrap; }
li > ul, li > ol { margin: .2em 0; }
blockquote {
  margin: 0; padding: .1em 0 .1em 1.1em;
  border-left: 3px solid rgba(127,127,127,.45); opacity: .92;
}
.fence {
  border-left: 3px solid currentColor; opacity: .85;
  padding: .2em 0 .2em 1em; margin: 0;
}
.fence > .fence-name {
  font-size: .78em; letter-spacing: .12em;
  text-transform: uppercase; opacity: .6; margin-bottom: .3em;
}
""".strip()

ALIGN = {"Center": "align-center", "Right": "align-right", "Left": "align-left"}

# 行内强调的无歧义写法（§6.5 注册的指令）
EMPH_TAGS = {"Bold": "strong", "Italic": "em", "Strike": "del", "Underline": "u"}


def _nodes_html(nodes) -> str:
    out: list[str] = []
    for n in nodes:
        if isinstance(n, Text):
            out.append(html.escape(n.value, quote=False))
        elif isinstance(n, Code):
            out.append("<code>" + html.escape(n.text, quote=False) + "</code>")
        elif isinstance(n, Bold):
            out.append("<strong>" + _nodes_html(n.children) + "</strong>")
        elif isinstance(n, Italic):
            out.append("<em>" + _nodes_html(n.children) + "</em>")
        elif isinstance(n, Strike):
            out.append("<del>" + _nodes_html(n.children) + "</del>")
        elif isinstance(n, Link):
            href = html.escape(n.dest, quote=True)
            out.append(f'<a href="{href}">' + _nodes_html(n.children) + "</a>")
        elif isinstance(n, Image):
            src = html.escape(n.dest, quote=True)
            alt = html.escape(n.alt, quote=True)
            out.append(f'<img src="{src}" alt="{alt}">')
        elif isinstance(n, Inline):
            tag = EMPH_TAGS.get(n.name)
            if tag and n.kind == "bracket":
                inner = _nodes_html(parse_inline(n.arg, None))
                out.append(f"<{tag}>{inner}</{tag}>")
            elif n.kind == "paren":
                out.append(html.escape(f"@{n.name}({n.arg})", quote=False))
            elif n.kind == "bracket":
                out.append(html.escape(f"@{n.name}[{n.arg}]", quote=False))
            else:
                out.append(html.escape(f"@{n.name}", quote=False))
    return "".join(out)


def inline_html(text: str) -> str:
    """走真正的行内解析器，保证与规范一致。"""
    return _nodes_html(parse_inline(text, None))


def render_table(t) -> str:
    def cell(tag, text, align, head=False):  # noqa: ARG001
        style = f' style="text-align:{align}"' if align else ""
        return f"<{tag}{style}>{inline_html_text(text)}</{tag}>"

    parts = ["<table><thead><tr>"]
    parts += [cell("th", h, a, True) for h, a in zip(t.header, t.aligns)]
    parts.append("</tr></thead><tbody>")
    for row in t.rows:
        parts.append("<tr>")
        parts += [cell("td", c, a) for c, a in zip(row, t.aligns)]
        parts.append("</tr>")
    parts.append("</tbody></table>")
    return "".join(parts)


def render_list(lst) -> str:
    tag = "ol" if lst.ordered else "ul"
    items = []
    for it in lst.items:
        box = ""
        if it.task is not None:
            box = ('<input type="checkbox" disabled' + (" checked" if it.task else "") + "> ")
        inner = box + inline_html_text(it.text)
        if it.children:
            inner += render_list(List(lst.ordered, it.children))
        cls = ' class="task"' if it.task is not None else ""
        items.append(f"<li{cls}>{inner}</li>")
    return f"<{tag}>" + "".join(items) + f"</{tag}>"


def inline_html_text(text: str) -> str:
    return _nodes_html(parse_inline(text, None))


def render_nodes(nodes) -> list[str]:
    out: list[str] = []
    for n in nodes:
        if isinstance(n, Blank):
            out.extend('<div class="blank"></div>' for _ in range(n.count))
        elif isinstance(n, Heading):
            out.append(f"<h{n.level}>{inline_html(n.text)}</h{n.level}>")
        elif isinstance(n, Para):
            run: list[str] = []

            def flush() -> None:
                if run:
                    # 多逻辑行 = 作者刻意断行（诗句/台词），首行不缩进
                    cls = "para hard" if len(run) > 1 else "para"
                    out.append(
                        f'<p class="{cls}">' + "<br>".join(inline_html(t) for t in run) + "</p>"
                    )
                    run.clear()

            for node in parse_para(n.lines):
                if isinstance(node, LineAttr):
                    flush()
                    cls = "line " + ALIGN.get(node.name, "")
                    out.append(f'<div class="{cls}">{inline_html(node.content)}</div>')
                else:
                    run.append(node.text)
            flush()
        elif isinstance(n, Table):
            out.append(render_table(n))
        elif isinstance(n, List):
            out.append(render_list(n))
        elif isinstance(n, Quote):
            out.append("<blockquote>" + "\n".join(render_nodes(n.body)) + "</blockquote>")
        elif isinstance(n, CodeBlock):
            cls = f' class="language-{html.escape(n.info)}"' if n.info else ""
            body = html.escape("\n".join(n.lines), quote=False)
            out.append(f"<pre><code{cls}>{body}</code></pre>")
        elif isinstance(n, Fence):
            inner = "\n".join(render_nodes(n.body))
            out.append(
                f'<div class="fence"><div class="fence-name">{html.escape(n.name)}</div>'
                f"{inner}</div>"
            )
    return out


def render(raw: bytes) -> str:
    header = ensure_supported(sniff(raw))
    body = split_body(raw, header).decode("utf-8")
    inner = "\n".join(render_nodes(parse_blocks(split_lines(body))))
    return (
        "<!doctype html><meta charset=utf-8>"
        f"<style>{CSS}</style><title>Zalgo Kompiler preview</title>"
        f"<body>{inner}</body>"
    )


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "examples/golden-flower.zh.zk"
    with open(path, "rb") as f:
        print(render(f.read()))
