#!/usr/bin/env python3
"""薄壳：`python3 cli/python/preview.py 文件.ham > out.html`。

真正的实现在 hammc/render.py；需要完整 CLI 时用 `python3 cli/python/hamc.py`。
留着只是为了命令行里少打几个字——测试与发布包都直接用 render.py。
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "hammc"))

from render import render, render_file  # noqa: E402,F401

if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "examples/golden-flower.zh.ham"
    sys.stdout.write(render_file(path))
