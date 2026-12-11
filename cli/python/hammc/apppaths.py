"""源码布局与 PyInstaller 冻结布局下的路径判断。

0.2 起没有任何静态资源随包发布——CJK 区间表随折行接续一起删掉了（§5.13），
所以这里只剩「我是不是被冻进了可执行文件」这一个问题。

将来若要重新引入数据文件，把那套「`--add-data` + `sys._MEIPASS`」的规则
加在本文件里，别散到各处：冻结后 `__file__` 指向 exe 内部的临时解包路径，
照它找资源必然落空。
"""

from __future__ import annotations

import sys


def frozen() -> bool:
    """是不是 PyInstaller 打出来的可执行文件。"""
    return bool(getattr(sys, "frozen", False)) and hasattr(sys, "_MEIPASS")
