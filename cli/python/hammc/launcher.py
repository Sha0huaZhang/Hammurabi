"""Hammurabi Launcher（`.hl`）的执行器 —— 规范 §8。

`.hl` 的正文是 **Python 3 源码**，本格式不发明语法（§8.4）。因此本模块只管
三件格式层面的事，parse/exec 之外什么都不做：

1. 找到 `ham` 库——`from ham import *` 的来源（§8.7）；
2. 剥掉文件头，并用等量空行**保持行号**，使 traceback 指向 `.hl` 的真实行；
3. 在独立命名空间里 exec，并把 `hamc` 自身的栈帧从 traceback 里隐藏。

退出码：脚本的退出码即 `hamc` 的退出码，`SystemExit(n)` 直接生效（§8.4 规则 4）。
"""

from __future__ import annotations

import importlib.util
import os
import sys
import traceback

from i18n import T
from sniff import Header, HeaderError, ensure_supported, sniff, split_body

# 本模块文件。traceback 里必须隐藏：它是 hamc 的实现，不属于 .hl。
_SELF = os.path.abspath(__file__)


class LauncherError(HeaderError):
    """执行 `.hl` 时失败（读不到、不是 UTF-8、找不到库、语法错误）。"""

    exit_code = 1


def library_dir() -> str | None:
    """`ham.py` 所在目录。顺序：`$HAMC_LIB` → 本模块同目录 → `<prefix>/lib`。

    第二个候选同时覆盖仓库布局（`<repo>/cli/python/ham.py`）与发布包布局
    （包里也是 `cli/python/{hamc.py,ham.py,hammc/}`，相对位置相同）。
    """
    here = os.path.dirname(_SELF)
    candidates = []
    env = os.environ.get("HAMC_LIB")
    if env:
        candidates.append(env)
    candidates.append(here)                                   # 安装布局：同目录
    candidates.append(os.path.join(here, "..", "..", "python"))  # 仓库布局
    candidates.append(os.path.join(os.path.dirname(here), "lib"))  # <prefix>/lib
    for d in candidates:
        if os.path.isfile(os.path.join(d, "ham.py")):
            return os.path.normpath(d)
    return None


def header_lines(raw: bytes, header: Header) -> int:
    """文件头占掉的行数。正文行号加上它才是文件行号。"""
    return raw[: header.body_offset].count(b"\n")


def pad(body: str, lines: int) -> str:
    """用空行补齐被剥掉的头部，使行号不变。"""
    return "\n" * lines + body


def syntax_error(raw: bytes, header: Header, path: str) -> tuple[int, str] | None:
    """只编译不执行。返回 (文件行号, 消息)；无错返回 None。

    `check` 与 `run` 共用它，因此不会出现"check 通过但执行时报语法错"。
    """
    text = split_body(raw, header).decode("utf-8", "replace")
    try:
        compile(pad(text, header_lines(raw, header)), path, "exec")
    except SyntaxError as e:
        return (e.lineno or 0, T(
            f"Python 语法错误：{e.msg}", f"Python syntax error: {e.msg}"))
    return None


def _hidden(filename: str) -> bool:
    """traceback 里要隐藏的栈帧：hamc 自身与编译期伪文件名（`<ham>` 等）。"""
    return filename.startswith("<") or os.path.abspath(filename) == _SELF


def _print_traceback() -> None:
    """与 Swift 版同形：只列 `.hl` 与 `ham` 库的帧，不列驱动代码。"""
    etype, value, tb = sys.exc_info()
    out = ["Traceback (most recent call last):"]
    for f in traceback.extract_tb(tb):
        if _hidden(f.filename):
            continue
        out.append(f'  File "{f.filename}", line {f.lineno}, in {f.name}')
        if f.line:
            out.append("    " + f.line.strip())
    out.append(f"{etype.__name__}: {value}")
    sys.stderr.write("\n".join(out) + "\n")


def _exit_code(code) -> int:
    """`SystemExit` 的三种形态：None / int / 其他（打印后退出 1）。"""
    if code is None:
        return 0
    if isinstance(code, int):
        return code
    sys.stderr.write(str(code) + "\n")
    return 1


def run(path: str, raw: bytes | None = None) -> int:
    """执行 `.hl`，返回退出码。任何格式层面的失败都抛 `LauncherError`。"""
    if raw is None:
        try:
            with open(path, "rb") as fh:
                raw = fh.read()
        except OSError:
            raise LauncherError(T(f"无法读取 {path}", f"cannot read {path}"))

    header = sniff(raw)
    if header is None or not header.launcher:
        raise LauncherError(T(
            f"{path} 不是 Hammurabi Launcher 脚本（缺少 %!HL 文件头）",
            f"{path} is not a Hammurabi Launcher script (missing %!HL header)"))
    ensure_supported(header)

    try:
        text = split_body(raw, header).decode("utf-8")
    except UnicodeDecodeError:
        raise LauncherError(T("正文不是合法 UTF-8", "body text is not valid UTF-8"))

    body = pad(text, header_lines(raw, header))
    try:
        code = compile(body, path, "exec")
    except SyntaxError as e:
        raise LauncherError(T(
            f"第 {e.lineno} 行：Python 语法错误：{e.msg}",
            f"line {e.lineno}: Python syntax error: {e.msg}"))

    lib = library_dir()
    if lib is None:
        # 冻结包里 ham 是打进可执行文件的模块（PyInstaller --hidden-import ham），
        # 磁盘上没有 ham.py 可找——只要 import 得到就算就位。
        if importlib.util.find_spec("ham") is None:
            raise LauncherError(T(
                "找不到 ham 库（ham.py）；请重新安装，或设置 HAMC_LIB 指向它",
                "cannot find the ham library (ham.py); reinstall, or point HAMC_LIB at it"))

    # 脚本目录进 sys.path[0]：让 .hl 能 import 同目录的模块，与 python x.py 一致。
    script_dir = os.path.dirname(os.path.abspath(path))
    for entry in (lib, script_dir):
        if entry and entry not in sys.path:
            sys.path.insert(0, entry)

    ns = {"__name__": "__main__", "__file__": path, "__builtins__": __builtins__}
    saved_argv = sys.argv
    sys.argv = [path]
    try:
        exec("from ham import *", ns)          # §8.4 规则 2：隐式前奏
        exec(code, ns)
    except SystemExit as e:
        return _exit_code(e.code)
    except BaseException:                       # noqa: BLE001 —— 脚本的任何异常都是脚本的
        _print_traceback()
        return 1
    finally:
        sys.argv = saved_argv
    return 0
