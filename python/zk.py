"""zk —— Zalgo Kompiler 的自动化库。

`.zg` 脚本正文是**普通 Python**，本模块只是往里注入一组函数，
不引入新语法、不隐藏行为。

    #!/usr/bin/env zkc
    %!ZG 1.0

    for pkg in ["bat", "fzf"]:
        install(pkg)

    require_tool("bat")

设计原则：

1. **可预测**：每个函数都是标准库的薄封装，行为即文档。
2. **不隐藏**：没有隐式重试、没有魔法路径、没有全局状态。
3. **跨平台**：`run` 直接 exec（不经 shell），全平台同义；
   `sh` 显式要求 POSIX shell，没有就报错而不是静默换 cmd。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

__all__ = [
    "run",
    "sh",
    "which",
    "exists",
    "fail",
    "read",
    "write",
    "say",
    "require_tool",
    "require_path",
    "install",
    "LAUNCHER_VERSION",
]

LAUNCHER_VERSION = "1.0"

# 行缓冲：保证 print 与子进程输出顺序一致
try:
    sys.stdout.reconfigure(line_buffering=True)
except Exception:  # 非终端或旧解释器
    pass


# ---------------------------------------------------------------- 执行


def run(*args, check=True, capture=False, cwd=None, env=None, input=None):
    """直接 exec 一个程序，**不经过 shell**。

    run("wave", "install", "bat")
    run(["wave", "install", "bat"])

    跨平台语义一致：参数怎么传进去，程序就怎么收到，
    不需要考虑引号、通配符、变量展开。
    """
    if len(args) == 1 and isinstance(args[0], (list, tuple)):
        args = tuple(args[0])
    try:
        return subprocess.run(
            list(args),
            check=check,
            text=True,
            capture_output=capture,
            cwd=cwd,
            env=env,
            input=input,
        )
    except FileNotFoundError:
        fail("找不到命令：%s" % (args[0] if args else ""))
    except subprocess.CalledProcessError as e:
        if check:
            fail("命令失败（退出码 %d）：%s" % (e.returncode, " ".join(map(str, args))))
        return e


def sh(command, check=True, capture=False, cwd=None):
    """用 POSIX `sh` 执行一段命令串。

    只有确实需要管道、通配符、变量展开时用它。否则用 run()。

    没有 POSIX shell 的平台（Windows）**必须失败**，
    **不会**静默替换成 cmd.exe 或 PowerShell——否则同一份脚本
    在两个平台会做不同的事。
    """
    if os.name == "nt":
        fail("sh() 需要 POSIX shell，此平台没有；请改用 run()")
    try:
        return subprocess.run(
            command,
            shell=True,
            executable="/bin/sh",
            check=check,
            text=True,
            capture_output=capture,
            cwd=cwd,
        )
    except subprocess.CalledProcessError as e:
        if check:
            fail("shell 命令失败（退出码 %d）：%s" % (e.returncode, command))
        return e


# ---------------------------------------------------------------- 环境


def which(name):
    """等价于 `command -v`；找不到返回 None。"""
    return shutil.which(name)


def exists(path):
    """路径是否存在；支持 `~`。"""
    return os.path.exists(os.path.expanduser(path))


def read(path):
    with open(os.path.expanduser(path), encoding="utf-8") as f:
        return f.read()


def write(path, text):
    with open(os.path.expanduser(path), "w", encoding="utf-8") as f:
        f.write(text)


# ---------------------------------------------------------------- 断言


def fail(message):
    """打印错误并退出码 1。用于表达"到此为止"。"""
    print("error: " + str(message), file=sys.stderr)
    raise SystemExit(1)


def require_tool(name):
    """要求某个可执行文件在 PATH 上，否则失败。"""
    if not which(name):
        fail("需要命令 %s，但 PATH 上找不到" % name)


def require_path(path):
    """要求某个路径存在，否则失败。"""
    if not exists(path):
        fail("需要路径 %s，但它不存在" % path)


def say(*args):
    """打印一行进度信息；只是为了让人看清脚本在做什么。"""
    print(" ".join(str(a) for a in args))


# ---------------------------------------------------------------- 包管理器


def install(*packages):
    """调用包管理器安装包。

    优先用 PATH 上的 `wave`。1.0 只做这一层薄封装，
    不实现任何重试或状态记录。
    """
    if not packages:
        return None
    wave = which("wave")
    if not wave:
        fail("找不到 wave（Summerwave 包管理器）；无法安装：%s" % ", ".join(packages))
    for pkg in packages:
        say("install", pkg)
        run(wave, "install", pkg)
