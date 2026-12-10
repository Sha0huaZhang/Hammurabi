"""最小 i18n：中英二选一。非规范，供参考实现共用。

选择顺序（与 Swift 版一致）：
  1. 显式 set_lang()
  2. HAM_LANG
  3. LC_ALL / LC_MESSAGES / LANG（C / POSIX 视为"没有信号"）
  4. 系统语言（macOS 读 AppleLanguages，与 LANG 无关）
  5. 默认 en

第 4 步是必需的：macOS 终端常见 `LANG=C.UTF-8` 而系统语言是中文，
若把 C 当英文，用户会莫名看到英文报错。
"""

from __future__ import annotations

import os
import sys

_LANG: str | None = None


def _system_language() -> str | None:
    """系统语言：Windows 读 UI 语言，macOS 读 AppleLanguages。

    两者都与 LANG/LC_* 无关——这是必需的：macOS 终端常见 `LANG=C.UTF-8` 而系统
    语言是中文；Windows 则根本没有 LANG，不查 UI 语言就永远会落到英文。
    """
    if sys.platform == "win32":
        try:
            import ctypes
            # LCID 的低 10 位是主语言 ID，0x04 = 中文
            lcid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            return "zh" if (lcid & 0x3FF) == 0x04 else "en"
        except Exception:
            return None
    if sys.platform != "darwin":
        return None
    try:
        import subprocess
        out = subprocess.run(["defaults", "read", "-g", "AppleLanguages"],
                             capture_output=True, text=True, timeout=2).stdout
    except Exception:
        return None
    # 形如 ("zh-Hans-CN", "en-US")
    for token in out.replace("(", " ").replace(")", " ").replace(",", " ").split():
        token = token.strip('"; ')
        if token.startswith("zh"):
            return "zh"
        if token.startswith("en"):
            return "en"
    return None


def lang() -> str:
    global _LANG
    if _LANG is None:
        _LANG = "en"
        v = os.environ.get("HAM_LANG", "").strip()
        if v:
            _LANG = "zh" if v.lower().startswith("zh") else "en"
        else:
            for key in ("LC_ALL", "LC_MESSAGES", "LANG"):
                cur = os.environ.get(key, "").strip()
                if cur and cur not in ("C", "POSIX") and not cur.startswith("C."):
                    _LANG = "zh" if cur.lower().startswith("zh") else "en"
                    break
            else:
                _LANG = _system_language() or "en"
    return _LANG


def set_lang(tag: str | None) -> None:
    global _LANG
    _LANG = None if tag is None else ("zh" if tag.lower().startswith("zh") else "en")


def T(zh: str, en: str) -> str:
    return zh if lang() == "zh" else en
