#!/usr/bin/env python3
"""双实现比对：同一份 .ham 在 Swift（hamc）与 Python（preview）下正文必须逐字节一致。

    python3 cli/crosscheck.py [文件...]        # 默认比对 examples/ 全部

只比 `<body>` 之后的部分：两套实现的 CSS 有意不同（Swift 版带语法高亮配色），
正文才是规范约束的对象。

退出码：0 全部一致 / 1 有分歧 / 2 用法或环境问题
"""

from __future__ import annotations

import glob
import os
import platform
import subprocess
import sys
import tempfile

CLI = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(CLI)
sys.path.insert(0, os.path.join(CLI, "python", "hammc"))
sys.path.insert(0, os.path.join(CLI, "python"))

import render as preview  # noqa: E402 —— 直接用渲染器，不经过已删除的 preview 薄壳


def body(html: str) -> str:
    marker = "<body>"
    i = html.find(marker)
    return html[i:] if i >= 0 else html


def swift_exe() -> str:
    """Swift 二进制怎么找。

    优先用 build/ 里刚编出来的那份：PATH 上常常还挂着一个几个月前装的老
    hamc（本机就出现过 /opt/macwave/bin/hamc 是 0.1.1、盖在 0.2.0 前面），
    那种情况下比对结论会指向早已删掉的代码，比跑不起来更糟。
    HAMC_SWIFT 可显式覆盖，CI 与手工都用得上。
    """
    env = os.environ.get("HAMC_SWIFT")
    if env:
        return env
    arch = "arm64" if platform.machine() in ("arm64", "aarch64") else "x86_64"
    cand = os.path.join(ROOT, "build", f"hamc-{arch}")
    if os.access(cand, os.X_OK):
        return cand
    return "hamc"


def swift_render(path: str) -> tuple[bool, str]:
    r = subprocess.run([swift_exe(), "--plain", path], capture_output=True, text=True)
    if r.returncode != 0:
        return False, r.stderr.strip()
    return True, body(r.stdout)


def python_render(path: str) -> tuple[bool, str]:
    try:
        with open(path, "rb") as f:
            return True, body(preview.render(f.read()))
    except Exception as e:  # noqa: BLE001 —— 报错文本本身就是要比对的对象
        return False, f"error: {e}"


# ------------------------------------------------------------------ CLI 行为
#
# 正文一致不等于行为一致。用户实际接触的是退出码与报错文案，所以这一层也要比。
# 语言用 HAM_LANG 传，不用 --lang：`--lang` 的位置会改变位置参数的解析，
# 那样比出来的差异是自己的测试写法造成的，不是实现差异。

HAM = "%!HAM 0.2\n"
HL = "%!HL 0.2\n"
SHEBANG = "#!/usr/bin/env hamc\n"

FIXTURES = {
    "img.ham": "%!HAM 0.2\n\n![图](nope.png){width=40%}\n",
    "ok.hl": SHEBANG + HL + '\nsay("hello")\nsay("world")\n',
    "fail.hl": HL + '\nsay("before")\nrequire_tool("no-such-tool-xyz")\n',
    "raise.hl": HL + '\nraise RuntimeError("boom")\n',
    "exit.hl": HL + "\nimport sys\nsys.exit(5)\n",
    "bad.hl": HL + "\ndef broken(:\n",
    "v2.hl": "%!HL 2.0\n\nx = 1\n",
    "plain.ham": HAM + "\n# 标题\n\n段落\n",
    # 标题带属性链（§6.7）：Python 版曾在这里对旧版单属性结构取 `.name` 直接崩，
    # 而 `check` 走的是另一条路径、照样报"通过"——只有真渲染才暴露。
    "head-attr.ham": HAM + "\n## ^Right 右对齐的标题\n\n## ^Center^Indent=2 居中且缩进\n",
    "bad.ham": HAM + "\n::: Nope\n:::\n",
    "v2.ham": "%!HAM 2.0\n\n正文\n",
    "page.html": "<!doctype html><meta charset=utf-8>\n",
}

# (标签, argv, 是否只比正文) —— argv 里的相对路径按临时目录解析
CLI_CASES = [
    ("无参数", [], False),
    ("帮助", ["-h"], False),
    ("文件不存在", ["missing.ham"], False),
    ("HTML 当输入", ["page.html"], False),
    ("多余的参数", ["plain.ham", "out.html"], False),
    ("-o 缺值", ["-o"], False),
    ("未知选项", ["--bogus", "plain.ham"], False),
    ("-v 与 -V 的大小写误会", ["-v"], False),
    ("渲染到 stdout", ["plain.ham", "--stdout"], True),
    ("渲染标题属性链", ["head-attr.ham", "--stdout"], True),
    ("check 缺文件", ["check"], False),
    ("check 坏 .ham", ["check", "bad.ham"], False),
    ("check 版本不支持", ["check", "v2.ham"], False),
    ("check 好的 .hl", ["check", "ok.hl"], False),
    ("check 坏 .hl", ["check", "bad.hl"], False),
    ("check .hl 版本不支持", ["check", "v2.hl"], False),
    ("执行 .hl", ["ok.hl"], False),
    ("执行 .hl 失败", ["fail.hl"], False),
    ("执行 .hl 抛异常", ["raise.hl"], False),
    ("执行 .hl 自定义退出码", ["exit.hl"], False),
    ("执行 .hl 语法错误", ["bad.hl"], False),
    ("执行 .hl 版本不支持", ["v2.hl"], False),
    (".hl 拒收 -o", ["ok.hl", "-o", "o.html"], False),
    ("check 缺图（warning 不改退出码）", ["check", "img.ham"], False),
]


def run_cli(cmd: list[str], args: list[str], cwd: str, lang: str):
    env = dict(os.environ, HAM_LANG=lang)
    return subprocess.run(cmd + args, cwd=cwd, capture_output=True, text=True, env=env)


def compare_cli() -> int:
    py_cmd = [sys.executable, os.path.join(CLI, "python", "hamc.py")]
    with tempfile.TemporaryDirectory() as d:
        for name, text in FIXTURES.items():
            with open(os.path.join(d, name), "w", encoding="utf-8") as f:
                f.write(text)

        failed = 0
        for lang in ("zh", "en"):
            for label, args, only_body in CLI_CASES:
                s = run_cli([swift_exe()], args, d, lang)
                p = run_cli(py_cmd, args, d, lang)
                s_out = body(s.stdout) if only_body else s.stdout
                p_out = body(p.stdout) if only_body else p.stdout
                if (s.returncode, s_out, s.stderr.rstrip()) == (p.returncode, p_out, p.stderr.rstrip()):
                    continue
                failed += 1
                print(f"不一致  [{lang}] {label}: hamc {' '.join(args)}")
                if s.returncode != p.returncode:
                    print(f"  退出码   Swift={s.returncode}  Python={p.returncode}")
                if s_out != p_out:
                    print(f"  stdout   Swift={s_out[:200]!r}")
                    print(f"           Python={p_out[:200]!r}")
                if s.stderr.rstrip() != p.stderr.rstrip():
                    print(f"  stderr   Swift={s.stderr.rstrip()[:300]!r}")
                    print(f"           Python={p.stderr.rstrip()[:300]!r}")
        total = len(CLI_CASES) * 2
        print()
        print(f"CLI 行为：{total} 项，" + ("全部一致" if not failed else f"{failed} 个不一致"))
        return failed


def compare_output_paths() -> int:
    """`-o` 到别处时资源路径必须重写（§6.12）。

    只看 `--stdout` 抓不到这个：两边都原样输出，看起来一致，
    而真正落盘的那份 HTML 在 Python 版里会全断（Swift 版早就重写了）。
    所以这条要真跑 `-o`，再比写出来的文件。
    """
    doc = "%!HAM 0.2\n\n![图](images/a.png){width=50%}\n\n[链接](other/b.html)\n"
    # 1x1 透明 PNG，够让文件存在、又不占地方
    png = bytes.fromhex(
        "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
        "1f15c4890000000a49444154789c6360000002000154a24f5f"
        "0000000049454e44ae426082")
    # 源是 src/doc.ham、图在 src/images/a.png：从 out/ 看过去是 ../src/images/…
    cases = [("输出到子目录", "out/doc.html", "../src/images/a.png"),
             ("输出到源目录", "src/doc.html", "images/a.png")]
    failed = 0
    for label, out_rel, want in cases:
        bodies = {}
        for side in ("swift", "python"):
            with tempfile.TemporaryDirectory() as d:
                os.makedirs(os.path.join(d, "src", "images"))
                os.makedirs(os.path.join(d, "out"))          # hamc 不负责建目录
                os.makedirs(os.path.join(d, "src", "other"))
                with open(os.path.join(d, "src", "images", "a.png"), "wb") as f:
                    f.write(png)
                with open(os.path.join(d, "src", "doc.ham"), "w", encoding="utf-8") as f:
                    f.write(doc)
                cmd = ([swift_exe()] if side == "swift"
                       else [sys.executable, os.path.join(CLI, "python", "hamc.py")])
                run_cli(cmd, ["src/doc.ham", "-o", out_rel], d, "zh")
                written = os.path.join(d, out_rel)
                bodies[side] = (open(written, encoding="utf-8").read()
                                if os.path.exists(written) else "")
        sb, pb = body(bodies["swift"]), body(bodies["python"])
        got = ""
        for token in ('src="', 'href="'):
            i = pb.find(token)
            if i >= 0:
                got = pb[i + len(token):pb.index('"', i + len(token))]
                break
        if sb == pb and got == want:
            continue
        failed += 1
        print(f"不一致  {label}（-o {out_rel}）")
        if got != want:
            print(f"  期望首个资源路径 {want!r}，Python 给了 {got!r}")
        if sb != pb:
            print(f"  body   Swift={sb[:160]!r}")
            print(f"         Python={pb[:160]!r}")
    print()
    print(f"输出路径：{len(cases)} 项，" + ("全部一致" if not failed else f"{failed} 个不一致"))
    return failed


def main(argv: list[str]) -> int:
    if "--cli-only" in argv:
        return 1 if (compare_cli() + compare_output_paths()) else 0
    files = [a for a in argv[1:] if not a.startswith("-")] or sorted(
        glob.glob(os.path.join(ROOT, "examples", "*.ham"))
        + glob.glob(os.path.join(ROOT, "examples", "*.hammu"))
    )
    if not files:
        print("没有可比对的文件", file=sys.stderr)
        return 2

    failed = 0
    for path in files:
        s_ok, s_out = swift_render(path)
        p_ok, p_out = python_render(path)
        name = os.path.relpath(path, ROOT)
        if s_ok != p_ok:
            failed += 1
            print(f"不一致  {name}")
            print(f"  Swift : {'成功' if s_ok else '失败'}")
            print(f"  Python: {'成功' if p_ok else '失败'}")
            continue
        if s_out.strip() != p_out.strip():
            failed += 1
            print(f"不一致  {name}")
            # 指出第一处差异，便于定位
            limit = min(len(s_out), len(p_out))
            i = next((k for k in range(limit) if s_out[k] != p_out[k]), limit)
            print(f"  首个差异在第 {i} 字节")
            print(f"  Swift : {s_out[max(0, i - 60):i + 90]!r}")
            print(f"  Python: {p_out[max(0, i - 60):i + 90]!r}")
            continue
        print(f"一致    {name}")

    print()
    print(f"{len(files)} 个文件，" + ("全部一致" if not failed else f"{failed} 个不一致"))
    failed += compare_cli()
    failed += compare_output_paths()
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
