"""最小 i18n：中英二选一。非规范，供参考实现共用。

选择顺序（与 Swift 版一致，唯一差别见下）：
  1. 显式 set_lang()
  2. HAM_LANG
  3. LC_ALL / LC_MESSAGES / LANG（C / POSIX 视为"没有信号"）
  4. 默认 en

Swift 版在第 3 步之后还会读系统语言（macOS 的 AppleLanguages），
Python 参考实现只读环境变量——因此跨实现对比报错文案时应显式设 HAM_LANG。
"""

import os

_LANG: str | None = None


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
    return _LANG


def set_lang(tag: str | None) -> None:
    global _LANG
    _LANG = None if tag is None else ("zh" if tag.lower().startswith("zh") else "en")


def T(zh: str, en: str) -> str:
    return zh if lang() == "zh" else en
