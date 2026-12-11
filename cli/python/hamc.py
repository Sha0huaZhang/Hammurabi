#!/usr/bin/env python3
"""`hamc` 的 Python 实现 —— 与 Swift 版（cli/swift/main.swift）逐项对齐。

    hamc 文档.ham                 终端里 → 渲染并打开浏览器
    hamc 文档.ham -o out.html     写入文件，并提示如何查看
    hamc 文档.ham --open          渲染后打开浏览器
    hamc 文档.ham --stdout        输出 HTML 到 stdout
    hamc 文档.ham --plain         关闭语法高亮（Python 版本就没有高亮，接受即可）
    hamc check 文档.ham...        只检查，输出 file:line: error: …
    hamc 脚本.hl                 作为 Python 脚本执行（§8）
    hamc --test                   跑 Python 侧的测试
    hamc --lang zh|en             消息语言

退出码：0 成功 / 1 内容错误 / 2 用法错误 / 3 版本不支持
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import webbrowser
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
# 实现模块在 hammc/（同级），测试在 tests/（同级）。
REF = os.path.join(HERE, "hammc")
TESTS = os.path.join(HERE, "tests")
for _p in (HERE, REF, TESTS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import apppaths  # noqa: E402
import i18n  # noqa: E402
import hamparse  # noqa: E402
import check as checker  # noqa: E402
import launcher  # noqa: E402
import render as renderer  # noqa: E402
import serve as serve_mod  # noqa: E402
from sniff import HeaderError, sniff  # noqa: E402
from i18n import T  # noqa: E402

VERSION = "0.2.0"

# Windows 上输出编码有两条不同的路，容易踩：
#   · 写控制台：Python 走 WriteConsoleW，什么字符都行，与代码页无关
#   · 重定向/管道：用**系统 ANSI 编码**（中文 Windows 是 cp936，英文是 cp1252），
#     而 chcp 只改控制台代码页、管不到这里
# 结果是 cp1252 的英文 Windows 上连中文都编不出，整条帮助会变成 "???" 或被
# UnicodeEncodeError 打断。所以重定向时统一写 UTF-8：不崩、也不丢字符。
if sys.platform == "win32":
    for _stream in (sys.stdout, sys.stderr):
        try:
            if not _stream.isatty():
                _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

HELP_ZH = """用法: hamc <文件.ham> [选项]
      hamc check <文件.ham|.hl>...   只检查，不渲染
      hamc <文件.hl>                 作为 Python 脚本执行

  -o, --output <路径>   写入指定文件（写完不自动打开，会提示打开的命令）
      --open            渲染后在浏览器打开；与 -o 同用时打开写出的那个文件
      --stdout          强制输出 HTML 到 stdout（管道时自动如此）
      --plain           关闭语法高亮
      --serve           起本地预览服务器，边改边看（默认 127.0.0.1:8712）
      --edit            配合 --serve：网页左侧可直接改字并 Cmd/Ctrl-S 存回
      --port <端口>     配合 --serve；0 表示随便挑一个空闲端口
      --lang <zh|en>    消息语言；默认依次取 HAM_LANG、LC_*、系统语言
  -V, --version         显示版本（小写 -v 预留给 --verbose）
      --test            运行内置自检
  -h, --help            显示本帮助

  --serve / --edit / --port 只有 Python 版提供；Swift 版不含本地预览服务器。

退出码: 0 成功 / 1 内容错误 / 2 用法错误 / 3 版本不支持
"""

HELP_EN = """usage: hamc <file.ham> [options]
       hamc check <file.ham|.hl>...  check only, no rendering
       hamc <file.hl>                run as a Python script

  -o, --output <path>   write to this file (does not open it; prints how to view)
      --open            open in a browser after rendering; with -o, opens that file
      --stdout          force HTML to stdout (automatic when piped)
      --plain           disable syntax highlighting
      --serve           serve a local preview that reloads as you edit (127.0.0.1:8712)
      --edit            with --serve: edit the source in the page, save with Cmd/Ctrl-S
      --port <port>     with --serve; 0 picks any free port
      --lang <zh|en>    message language; defaults to HAM_LANG, then LC_*, then system
  -V, --version         print version (lowercase -v is reserved for --verbose)
      --test            run built-in self-test
  -h, --help            show this help

  --serve / --edit / --port is Python-build only; the Swift build has no local server.

exit codes: 0 ok / 1 content error / 2 usage error / 3 unsupported version
"""


def err(msg: str, code: int = 1) -> "None":
    sys.stderr.write("error: " + msg + "\n")
    raise SystemExit(code)


def isatty(stream) -> bool:
    try:
        return stream.isatty()
    except Exception:
        return False


def take_lang(argv: list[str]) -> None:
    """`--lang` 必须在任何输出之前生效，所以先扫一遍。"""
    tag = None
    out: list[str] = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--lang":
            if i + 1 >= len(argv):
                err(T("--lang 需要 zh 或 en", "--lang takes zh or en"), 2)
            tag = argv[i + 1]
            i += 2
            continue
        if a.startswith("--lang="):
            tag = a.split("=", 1)[1]
            i += 1
            continue
        out.append(a)
        i += 1
    if tag:
        low = tag.lower()
        if not (low.startswith("zh") or low.startswith("en")):
            err(T("--lang 需要 zh 或 en", "--lang takes zh or en"), 2)
        i18n.set_lang(tag)
    argv[:] = out


def parse_port(text: str) -> int:
    try:
        port = int(text, 10)
    except ValueError:
        err(T(f"--port 要一个数字，不是 {text!r}", f"--port needs a number, not {text!r}"), 2)
    if not 0 <= port <= 65535:
        err(T(f"端口超出范围：{port}（0–65535）", f"port out of range: {port} (0-65535)"), 2)
    return port


def parse_args(argv: list[str]) -> dict:
    output = None
    open_after = False
    force_stdout = False
    plain = False
    serve = False
    edit = False
    port = serve_mod.DEFAULT_PORT
    port_given = False
    positionals: list[str] = []
    skip = False
    for i, a in enumerate(argv):
        if skip:
            skip = False
            continue
        if a in ("-o", "--output"):
            if i + 1 >= len(argv):
                err(T("--output 缺少参数", "--output needs a path"), 2)
            output = argv[i + 1]
            skip = True
        elif a.startswith("--output="):
            output = a.split("=", 1)[1]
        elif a == "--open":
            open_after = True
        elif a == "--stdout":
            force_stdout = True
        elif a == "--plain":
            plain = True
        elif a == "--serve":
            serve = True
        elif a == "--edit":
            edit = True
        elif a in ("--port", "--port="):
            if i + 1 >= len(argv):
                err(T("--port 缺少端口号", "--port needs a number"), 2)
            port = parse_port(argv[i + 1])
            port_given = True
            skip = True
        elif a.startswith("--port="):
            port = parse_port(a.split("=", 1)[1])
            port_given = True
        elif a == "-v":
            # 大小写混淆是这里最常见的误用。-v 预留给 --verbose（curl/python 的约定）
            err(T("-v 预留给 --verbose；显示版本请用 -V 或 --version",
                  "-v is reserved for --verbose; use -V or --version for the version"), 2)
        elif a.startswith("-"):
            err(T(f"未知选项 {a}（-h 查看用法）", f"unknown option {a} (try -h)"), 2)
        else:
            positionals.append(a)
    return {"output": output, "open": open_after, "stdout": force_stdout,
            "plain": plain, "serve": serve, "edit": edit, "port": port,
            "port_given": port_given,
            "positionals": positionals}


def cmd_check(files: list[str]) -> int:
    if not files:
        err(T("check 需要一个或多个文件（-h 查看用法）",
              "check needs one or more files (try -h)"), 2)
    problems = 0
    unsupported = False
    for f in files:
        try:
            with open(f, "rb") as fh:
                raw = fh.read()
        except OSError:
            err(T(f"无法读取 {f}", f"cannot read {f}"))
        for p in checker.lint(raw, f):
            where = f"{f}:{p.line}" if p.line > 0 else f
            if p.severity == "warning":
                # 警告不影响退出码：图可能是构建时才生成的
                sys.stderr.write(f"{where}: warning: {p.message}\n")
                continue
            problems += 1
            if p.exit_code == 3:
                unsupported = True
            sys.stderr.write(f"{where}: error: {p.message}\n")
    if problems == 0:
        sys.stderr.write(T(f"检查通过：{len(files)} 个文件\n",
                           f"ok: {len(files)} file(s)\n"))
        return 0
    return 3 if unsupported else 1


# 冻结构建的自检文档：只用到「渲染管线 / 上方注解 / 表格 / 头部 / CJK 表」
# 这些一旦打包漏东西就会断的环节。
_SMOKE_DOC = (
    "%!HAM 0.2\n# 冒烟\n\n正文 [汉]{かんじ}。\n\n::: Note\n注\n:::\n\n"
    "| a | b |\n| :--- | ---: |\n| 1 | 2 |\n"
)


def cmd_selftest() -> int:
    """冻结构建的自检：没有测试文件可跑，就真跑一遍管线。

    验的是**打包有没有漏东西**，不是格式细节（那是仓库里那 318 条单测的事）。
    最容易在冻结时丢掉的是 `hammc/` 下的数据文件与模板——冻结版没有源码目录。
    """
    html = ""
    try:
        html = renderer.render(_SMOKE_DOC.encode())
    except Exception as e:                      # noqa: BLE001
        sys.stderr.write(f"    render: {e}\n")

    checks: list[tuple[str, bool]] = [
        ("渲染管线", "<h1>冒烟</h1>" in html),
        ("上方注解", "<ruby>" in html),
        ("表格对齐", '<th style="text-align:left">' in html),
    ]
    try:
        checks.append(("头部识别", sniff(b"%!HL 0.2\n").launcher is True))
    except Exception as e:                      # noqa: BLE001
        sys.stderr.write(f"    sniff: {e}\n")
        checks.append(("头部识别", False))
    for name, ok in checks:
        sys.stderr.write(("ok   " if ok else "FAIL ") + name + "\n")
    bad = [n for n, ok in checks if not ok]
    if bad:
        sys.stderr.write(T(f"自检失败：{'、'.join(bad)}\n",
                           f"self-test failed: {', '.join(bad)}\n"))
        return 1
    sys.stderr.write(T(f"冻结构建自检通过（{len(checks)} 项）\n",
                       f"frozen build self-test passed ({len(checks)} checks)\n"))
    return 0


def cmd_test() -> int:
    """跑 Python 侧的测试。返回 0 表示全过。"""
    # 打包成 exe 之后没有解释器可以 fork，也没有测试文件；改为跑内置冒烟检查。
    if apppaths.frozen():
        return cmd_selftest()
    ref = os.path.normpath(TESTS)
    tests = ["test_sniff.py", "test_hamparse.py", "test_check.py", "test_launcher.py",
             "test_serve.py", "test_ham.py", "test_hamc.py"]
    failed = 0
    for t in tests:
        r = subprocess.run([sys.executable, os.path.join(ref, t)],
                           capture_output=True, text=True)
        if r.returncode != 0:
            failed += 1
            # 平时只报 ok，失败时才把子进程的输出原样放出来——否则调试只能靠重跑。
            sys.stderr.write(f"FAIL {t}\n")
            sys.stderr.write(r.stdout + r.stderr)
    if failed:
        sys.stderr.write(T(f"{failed} 个测试文件失败\n", f"{failed} test file(s) failed\n"))
        return 1
    msg = T("全部通过\n", "all passed\n")
    sys.stderr.write(msg)
    return 0


def decide_output(opts: dict, tty: bool) -> tuple["str | None", bool]:
    """决定写到哪、要不要打开。

    规则与 Swift 版逐条对齐：终端里默认开浏览器，管道里输出 HTML。
    `--stdout` 强制走管道分支，`-o` 直接指定目标，两者都压过"终端"这条。
    """
    target = opts["output"]
    open_after = opts["open"] or (tty and not opts["stdout"] and target is None)
    return target, open_after


def cmd_render(path: str, opts: dict) -> int:
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError:
        err(T(f"无法读取 {path}", f"cannot read {path}"))

    # %!HL：脚本，交给解释器（§8）。头部错误留给下面的 render 路径报同一份文案。
    try:
        header = sniff(raw)
    except HeaderError:
        header = None
    if header is not None and header.launcher:
        for key, flag in (("output", "-o"), ("open", "--open"),
                          ("stdout", "--stdout"), ("plain", "--plain")):
            if opts[key]:
                err(T(f"{flag} 只用于渲染 .ham；.hl 是脚本，直接 hamc {path} 执行",
                      f"{flag} only applies to rendering .ham; "
                      f".hl is a script — run it with: hamc {path}"), 2)
        try:
            return launcher.run(path, raw)
        except Exception as e:                # LauncherError / UnsupportedVersionError
            sys.stderr.write("error: " + (getattr(e, "message", None) or str(e)) + "\n")
            return getattr(e, "exit_code", 1)

    # 输出位置要先定，路径重写才知道基准在哪（§6.12 资源路径）
    target, open_after = decide_output(opts, isatty(sys.stdout))
    if target is None and open_after:
        stem = os.path.splitext(os.path.basename(path))[0]
        target = os.path.join(tempfile.gettempdir(), stem + ".html")

    try:
        html = renderer.render(raw, _path_context(path, target, open_after, opts))
    except Exception as e:                    # HamError / HeaderError 都带 message
        msg = getattr(e, "message", None) or str(e)
        # 退出码跟着异常类型走，不靠匹配文案——否则换个语言就失效
        code = getattr(e, "exit_code", 1)
        sys.stderr.write("error: " + msg + "\n")
        if raw.lstrip()[:15].lower().startswith((b"<!doctype", b"<html")):
            tip = T("       这文件看起来是渲染后的 HTML，不是 .ham 源文件。\n"
                    "       正确顺序是「输入在前、-o 在后」：\n"
                    "         hamc <输入.ham> -o <输出.html>\n",
                    "       this looks like rendered HTML, not a .ham source file.\n"
                    "       the order is: input first, -o last:\n"
                    "         hamc <input.ham> -o <output.html>\n")
            sys.stderr.write(tip)
        return code

    if target is not None:
        try:
            with open(target, "w", encoding="utf-8") as fh:
                fh.write(html)
        except OSError as e:
            err(T(f"无法写入 {target}：{e}", f"cannot write {target}: {e}"))
        sys.stderr.write(T(f"已写入 {target}\n", f"wrote {target}\n"))
        if open_after:
            # 不要手拼 "file://" + abspath：Windows 上会得到 file://C:\…
            # （少一个斜杠）。as_uri() 三个平台都对。
            webbrowser.open(Path(target).resolve().as_uri())
        else:
            sys.stderr.write(T(f"用浏览器打开：open {target}\n",
                               f"open it in a browser: open {target}\n"))
        return 0

    sys.stdout.write(html + "\n")
    return 0


def _path_context(source_path: str, target: "str | None",
                  open_after: bool, opts: dict):
    """按输出位置决定资源路径怎么算（§6.12）。

    本地目标的基准**永远是 .ham 所在目录**，所以写到别处就得换算，
    否则 `-o out/x.html` 会让 `images/a.png` 指向 `out/images/a.png`。
    与 Swift 版 main.swift 的同一段逐条对齐——crosscheck 会比对结果。
    """
    source_dir = os.path.dirname(os.path.abspath(source_path))
    if target is None:
        return renderer.PathContext()                 # --stdout：一律原样
    out_dir = os.path.dirname(os.path.abspath(target))
    if open_after and not opts["output"]:
        # 临时预览：规范允许改用 file:// 绝对路径（省去换算与相对路径歧义）
        return renderer.PathContext(source_dir, out_dir, absolute_local=True)
    return renderer.PathContext(source_dir, out_dir)


def cmd_serve(path: str, opts: dict) -> int:
    """起本地预览服务器：浏览器只是视图层，解析/渲染仍走 renderer。"""
    if opts["output"] or opts["stdout"]:
        err(T("--serve 自己负责显示，不能和 -o/--stdout 同用",
              "--serve does its own display; it cannot be combined with -o/--stdout"), 2)
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError:
        err(T(f"无法读取 {path}", f"cannot read {path}"))

    # .hl 是脚本，没有可以预览的排版（§8）
    try:
        header = sniff(raw)
    except HeaderError:
        header = None
    if header is not None and header.launcher:
        err(T(f"{path} 是 .hl 脚本，没有排版可预览；直接 hamc {path} 执行",
              f"{path} is a .hl script — there is no layout to preview; "
              f"run it with: hamc {path}"), 2)

    def note(msg: str) -> None:
        mode = T("可编辑", "editable") if opts["edit"] else T("只读", "read-only")
        sys.stderr.write(
            T(f"预览（{mode}）：{msg}\n       改文件会自动刷新；Ctrl-C 停止\n",
              f"serving ({mode}): {msg}\n       files reload automatically; Ctrl-C to stop\n"))

    def fail(msg: str) -> None:
        sys.stderr.write(T(f"error: 无法在端口 {opts['port']} 上起服务：{msg}\n",
                           f"error: cannot listen on port {opts['port']}: {msg}\n"))

    open_after = opts["open"] or isatty(sys.stdout)
    return serve_mod.run(path, renderer.render, port=opts["port"],
                         open_browser=open_after, note=note, fail=fail,
                         editable=opts["edit"])


def main(argv: list[str]) -> int:
    args = argv[1:]
    take_lang(args)

    if "--version" in args or "-V" in args:
        sys.stderr.write(f"hamc {VERSION}  (Hammurabi reference renderer, Python)\n")
        return 0
    if "--help" in args or "-h" in args or not args:
        sys.stdout.write(T(HELP_ZH, HELP_EN))
        return 0 if args else 2
    if "--test" in args:
        return cmd_test()

    if args[0] == "check":
        rest = [a for a in args[1:] if not a.startswith("-")]
        return cmd_check(rest)

    opts = parse_args(args)
    pos = opts["positionals"]
    if len(pos) > 1:
        exts = (".ham", ".hammu", ".hl")
        source_like = [p for p in pos if p.endswith(exts)]
        hint = ""
        if len(source_like) == 1:
            src = source_like[0]
            extra = next((p for p in pos if p != src), None)
            if extra:
                hint = (T(f"\n       看你的写法，应该是：\n         hamc {src} -o {extra}",
                          f"\n       you probably meant:\n         hamc {src} -o {extra}"))
        err(T(f"多余的参数：{pos[1]}\n       一次只处理一个输入文件，输出位置请用 -o。{hint}",
              f"unexpected argument: {pos[1]}\n       only one input file is accepted; "
              f"use -o for the output.{hint}"), 2)
    if not pos:
        err(T("缺少文件参数（-h 查看用法）", "missing file argument (try -h)"), 2)
    if opts["serve"]:
        return cmd_serve(pos[0], opts)
    if opts["port_given"] or opts["edit"]:
        flag = "--port" if opts["port_given"] else "--edit"
        err(T(f"{flag} 只在 --serve 时有用", f"{flag} only makes sense with --serve"), 2)
    return cmd_render(pos[0], opts)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
