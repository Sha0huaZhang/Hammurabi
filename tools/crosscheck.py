#!/usr/bin/env python3
"""双实现比对：同一份 .ham 在 Swift（hamc）与 Python（preview）下正文必须逐字节一致。

    python3 tools/crosscheck.py [文件...]        # 默认比对 examples/ 全部

只比 `<body>` 之后的部分：两套实现的 CSS 有意不同（Swift 版带语法高亮配色），
正文才是规范约束的对象。

退出码：0 全部一致 / 1 有分歧 / 2 用法或环境问题
"""

from __future__ import annotations

import glob
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "docs", "reference"))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import preview  # noqa: E402


def body(html: str) -> str:
    marker = "<body>"
    i = html.find(marker)
    return html[i:] if i >= 0 else html


def swift_render(path: str) -> tuple[bool, str]:
    r = subprocess.run(["hamc", "--plain", path], capture_output=True, text=True)
    if r.returncode != 0:
        return False, r.stderr.strip()
    return True, body(r.stdout)


def python_render(path: str) -> tuple[bool, str]:
    try:
        with open(path, "rb") as f:
            return True, body(preview.render(f.read()))
    except Exception as e:  # noqa: BLE001 —— 报错文本本身就是要比对的对象
        return False, f"error: {e}"


def main(argv: list[str]) -> int:
    files = argv[1:] or sorted(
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
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
