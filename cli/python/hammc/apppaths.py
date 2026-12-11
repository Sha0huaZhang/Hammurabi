"""源码布局与 PyInstaller 冻结布局下的路径解析。

两种布局的差别只在**静态资源在哪**：

| 布局 | 模块位置 | `testdata/` 位置 |
| --- | --- | --- |
| 源码 / 发布包 | `cli/python/hammc/*.py` | 模块旁边的 `testdata/` |
| PyInstaller | 编进可执行文件 | `--add-data` 放进 `sys._MEIPASS/hammc/` |

所以代码里**不要**再写 `dirname(__file__)` 去找数据文件，统一走 `data_dir()`。
冻结后 `__file__` 指向 exe 内部的临时解包路径，照它找资源必然落空。
"""

from __future__ import annotations

import os
import sys


def frozen() -> bool:
    """是不是 PyInstaller 打出来的可执行文件。"""
    return bool(getattr(sys, "frozen", False)) and hasattr(sys, "_MEIPASS")


def data_dir() -> str:
    """静态资源（`testdata/` 等）所在目录。"""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return os.path.join(base, "hammc")
    return os.path.dirname(os.path.abspath(__file__))
