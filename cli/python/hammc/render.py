"""`.ham` → HTML 的 Python 渲染器（非规范，参考实现的一部分）。

与 Swift 的 HamCore 同角色：解析 + 渲染都在这一侧。
`hamc.py` 是 CLI 入口。
"""

from __future__ import annotations

import html
import os
import urllib.parse

from sniff import HeaderError, LauncherNotRenderable, ensure_supported, sniff, split_body
from i18n import T
from hamparse import (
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
    BLOCK_NAMES,
    BODY_SIZE,
    LineAttr,
    List,
    ListItem,
    Para,
    Quote,
    Ruby,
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
html { --indent: 0; }   /* 主题可设为 2em；默认不自动缩进 */
body {
  max-width: 34em; margin: 3em auto; padding: 0 1.4em;
  font-family: "Iowan Old Style", "Songti SC", "Noto Serif CJK SC", serif;
  line-height: 1.9; font-size: var(--font-size, 17px);
}
h1, h2, h3, h4, h5, h6 {
  text-align: left; font-weight: 600; margin: 0; line-height: 1.4;
}
h1 { font-size: 1.7em; letter-spacing: .04em; }
h2 { font-size: 1.35em; }
h3 { font-size: 1.15em; }
h4, h5, h6 { font-size: 1em; }
/* 段首缩进不自动添加：行首空格是内容（§6.3 第 1 条），
   作者敲几个空格就是几个。主题可把 --indent 设为 2em 统一缩进。 */
.para { white-space: pre-wrap; text-indent: var(--indent); margin: 0; }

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
/* 字号级差：3 = 正文（不写即 3）。主题按 1.2 模数映射，行高随级微调。 */
.size-1 { font-size: .69em; line-height: 2.1; }
.size-2 { font-size: .83em; line-height: 2.0; }
.size-4 { font-size: 1.2em; line-height: 1.75; }
.size-5 { font-size: 1.44em; line-height: 1.6; }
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
  opacity: .6; margin-bottom: .3em;
}
/* 每种块靠「结构」区分，不靠颜色（§5.11）：边框样式/粗细、缩进、字号。 */
.fence-warning { border-left: 6px double currentColor; opacity: 1; }
.fence-tip { border-left-style: dashed; }
.fence-aside {
  border-left: 0; border-right: 1px solid currentColor;
  padding: 0 1em 0 0; text-align: right; font-size: .92em;
}
.fence-epigraph {
  border-left: 0; padding: .3em 2em; font-size: .92em;
}
.fence-epigraph > .fence-name { display: none; }
figure.figure { margin: 1.4em 0; text-align: center; }
figure.figure img { max-width: 100%; }
figure.figure > figcaption {
  font-size: .83em; line-height: 2.0; margin-top: .5em; text-align: center;
}
sup.fn { font-size: .68em; vertical-align: super; line-height: 0; margin-left: .1em; }
section.footnotes {
  font-size: .83em; line-height: 2.0; margin-top: 2.4em;
  border-top: 1px solid currentColor; padding-top: .6em; opacity: .85;
}
section.footnotes > ol { margin: 0; padding-left: 1.5em; }
hr.fence-rule {
  border: 0; border-top: 1px solid currentColor; opacity: .45;
  margin: 1.2em 0;
}
""".strip()

ALIGN = {"Center": "align-center", "Right": "align-right", "Left": "align-left"}

# 编号标签由主题提供（§6.4 规则 9）。参考实现默认中文。
FIGURE_LABEL = "图"

# 脚注与图号都按出现顺序编号，全文连续（§6.5 / §6.4）；每次 render 前清空。
_FOOTNOTES: list[str] = []
_FIGURES: list = []

# 块名 → 标签文本。§6.4 规定标签由主题提供；参考实现默认中文，
# 主题可用 [data-block] 选择器整体替换（含隐藏）。
BLOCK_LABELS = {
    "Note": "注",
    "Warning": "警告",
    "Tip": "技巧",
    "Aside": "旁注",
    "Epigraph": "题词",
}


def attr_style(node) -> str:
    """行级属性链 → 内联样式。`Indent` 用 em 表达，因此与字体无关（§6.6）。"""
    indent = node.value_of("Indent")
    if indent is not None:
        return f' style="text-indent:{indent}em"'
    return ""


def attr_class(node) -> str:
    """行级属性链 → class。多个属性各出一段，`Size` 的级差由 CSS 查表。"""
    out = ["line"]
    for name in node.names:
        if name in ALIGN:
            out.append(ALIGN[name])
        elif name == "Size" and node.value_of("Size") != BODY_SIZE:
            out.append(f"size-{node.value_of('Size')}")
    return " ".join(out)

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
            href = html.escape(_resolve(n.dest), quote=True)
            out.append(f'<a href="{href}">' + _nodes_html(n.children) + "</a>")
        elif isinstance(n, Ruby):
            out.append("<ruby>" + html.escape(n.base, quote=False)
                       + "<rt>" + html.escape(n.ruby, quote=False) + "</rt></ruby>")
        elif isinstance(n, Image):
            src = html.escape(_resolve(n.dest), quote=True)
            alt = html.escape(n.alt, quote=True)
            style = f' style="width:{n.width}%"' if n.width is not None else ""
            out.append(f'<img src="{src}" alt="{alt}"{style}>')
        elif isinstance(n, Inline):
            if n.name == "Footnote" and n.kind == "bracket":
                _FOOTNOTES.append(_nodes_html(parse_inline(n.arg, None)))
                out.append(f'<sup class="fn">{len(_FOOTNOTES)}</sup>')
                continue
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
            # 标题可以带属性链（§6.7）：`## ^Right 附录`。`^Size` 在标题上非法，
            # 所以这里只关心对齐与缩进——与 Swift 版输出逐字节一致。
            align = None
            if n.attr:
                align = next((ALIGN[k] for k in n.attr.names if k in ALIGN), None)
            cls = f' class="{align}"' if align else ""
            out.append(
                f"<h{n.level}{cls}{attr_style(n.attr) if n.attr else ''}>"
                f"{inline_html(n.text)}</h{n.level}>"
            )
        elif isinstance(n, Para):
            run: list[str] = []

            def flush() -> None:
                if run:
                    out.append(
                        '<p class="para">' + "<br>".join(inline_html(t) for t in run) + "</p>"
                    )
                    run.clear()

            for node in parse_para(n.lines):
                if isinstance(node, LineAttr):
                    flush()
                    out.append(
                        f'<div class="{attr_class(node)}"{attr_style(node)}>'
                        f"{inline_html(node.content)}</div>"
                    )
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
            if n.name == "Rule":
                out.append('<hr class="fence-rule">')
            elif n.name == "Figure":
                _FIGURES.append(n)
                out.append(
                    '<figure class="figure">'
                    + "\n".join(render_nodes(n.body))
                    + f'<figcaption>{FIGURE_LABEL} {len(_FIGURES)}'
                    + ("　" + inline_html(n.caption) if n.caption else "")
                    + "</figcaption></figure>"
                )
            else:
                label = BLOCK_LABELS.get(n.name, n.name)
                out.append(
                    f'<section class="fence fence-{n.name.lower()}" data-block="{n.name}">'
                    f'<div class="fence-name">{html.escape(label)}</div>'
                    + "\n".join(render_nodes(n.body))
                    + "</section>"
                )
    return out


class PathContext:
    """渲染时的路径基准（§6.12 资源路径）。

    规范要求：本地目标的基准目录**是 .ham 所在目录**，不是输出 HTML 所在目录。
    所以输出到别处时必须重写，否则 `-o out/x.html` 会让 `images/a.png`
    指向 `out/images/a.png` 而全部失效。

    与 Swift 版 `Render.PathContext` 语义逐字段对齐：

    | 场景 | source_dir | output_dir | absolute_local |
    | --- | --- | --- | --- |
    | `--stdout` | None | None | False → 一律原样 |
    | `-o out/x.html` | 源目录 | 输出目录 | False → 换算相对路径 |
    | `--open`（临时文件） | 源目录 | 临时目录 | True → 换成 file:// |
    """

    __slots__ = ("source_dir", "output_dir", "absolute_local")

    def __init__(self, source_dir: str | None = None,
                 output_dir: str | None = None,
                 absolute_local: bool = False) -> None:
        self.source_dir = source_dir
        self.output_dir = output_dir
        self.absolute_local = absolute_local


_NONE_PATHS = PathContext()
_paths = _NONE_PATHS


def _resolve(dest: str) -> str:
    """把本地目标换算到输出位置。远程、绝对路径、纯锚点一律原样。"""
    ctx = _paths
    if not dest or not ctx.source_dir:
        return dest
    if dest.startswith(("#", "//", "/")):
        return dest
    colon = dest.find(":")
    if colon >= 0 and (dest.find("/") < 0 or colon < dest.find("/")):
        return dest                      # https: mailto: data: …
    trimmed = dest[2:] if dest.startswith("./") else dest
    absolute = os.path.normpath(os.path.join(ctx.source_dir, trimmed))

    if ctx.absolute_local:
        return "file://" + urllib.parse.quote(absolute, safe="/")
    if ctx.output_dir is None:
        return dest
    out = os.path.normpath(os.path.abspath(ctx.output_dir))
    if out == os.path.normpath(os.path.abspath(ctx.source_dir)):
        return dest
    rel = os.path.relpath(absolute, out).replace(os.sep, "/")
    return rel


def render(raw: bytes, paths: "PathContext | None" = None) -> str:
    global _paths
    _paths = paths or _NONE_PATHS
    header = sniff(raw)
    if header is None:
        raise HeaderError(T("不是 .ham 文件（缺少 %!HAM 文件头）",
                            "not a .ham file (missing %!HAM header)"))
    if header.launcher:
        raise LauncherNotRenderable()
    ensure_supported(header)
    body = split_body(raw, header).decode("utf-8")
    _FOOTNOTES.clear()
    _FIGURES.clear()
    inner = "\n".join(render_nodes(parse_blocks(split_lines(body))))
    if _FOOTNOTES:
        items = "".join(f"<li>{t}</li>" for t in _FOOTNOTES)
        inner += f'\n<section class="footnotes"><ol>{items}</ol></section>'
    return (
        "<!doctype html><meta charset=utf-8>"
        f"<style>{CSS}</style><title>Hammurabi preview</title>"
        f"<body>{inner}</body>"
    )


def render_file(path: str) -> str:
    with open(path, "rb") as f:
        return render(f.read())
