"""Hammurabi 文件头识别的非规范参考实现。

行为规范见 docs/SPEC.md 的 §3（文件头）与 §4（版本策略）。
本模块只做识别与版本判定，不解析正文。
"""

from __future__ import annotations

from dataclasses import dataclass

from i18n import T

MAGIC = b"%!HAM"
LAUNCHER_MAGIC = b"%!HL"
SHEBANG = b"#!"
SPACE = 0x20
BOM = b"\xef\xbb\xbf"

# 头部行（含 LF）的最大字节数，保证在固定窗口内可完成判定。
HEADER_MAX_BYTES = 64
# shebang 行（含 LF）的最大字节数，取 Linux execve 对解释器行的实际上限。
SHEBANG_MAX_BYTES = 127
# sniff 需要读取的最大字节数。
SNIFF_WINDOW_BYTES = SHEBANG_MAX_BYTES + HEADER_MAX_BYTES
# 版本号单个分量的最大位数。
MAX_DIGITS = 9

# 本工具当前支持的世代。0 = 实验期，不承诺兼容（§4.1）。
# 0.2 取消了折行接续（§5.13），所以 1.x 的文件必须被显式拒绝——否则
# `foo\` + 换行 会从"接续"悄悄变成"字面反斜杠 + 硬换行"。
SUPPORTED_MAJOR = 0


class HeaderError(ValueError):
    """文件以魔数开头，但头部不符合规范。"""


class LauncherNotRenderable(HeaderError):
    """输入是 Hammurabi Launcher 脚本（`%!HL`）。它执行，不渲染（规范 §8）。"""

    exit_code = 1

    def __init__(self) -> None:
        super().__init__(T(
            "这是 Hammurabi Launcher 脚本（%!HL / .hl），由 hamc 作为解释器执行，"
            "不渲染成 HTML。详见规范 §8",
            "this is a Hammurabi Launcher script (%!HL / .hl): hamc runs it as a "
            "program, it is not rendered to HTML; see §8"))


class UnsupportedVersionError(HeaderError):
    """头部合法，但版本超出本工具支持范围。"""

    exit_code = 3

    def __init__(self, header: Header) -> None:
        self.header = header
        super().__init__(T(
            f"不支持的格式版本 {header}（当前支持 {SUPPORTED_MAJOR}.x）",
            f"unsupported format version {header} (this build supports {SUPPORTED_MAJOR}.x)"
        ))


@dataclass(frozen=True)
class Header:
    major: int
    minor: int
    # 正文起始偏移：已越过 BOM、可选 shebang 行与头部行（含行尾 LF，若有）。
    body_offset: int
    # `%!HL`（Launcher）为 True，`%!HAM` 为 False。两者共用同一套头部规则，
    # 但正文是不同物种（§5.10）：前者是 Python，后者是排版文本。
    launcher: bool = False

    def __str__(self) -> str:
        return f"{self.major}.{self.minor}"


def _parse_component(raw: bytes, what: str) -> int:
    if not raw:
        raise HeaderError(T(f"版本号缺少 {what}", f"version is missing {what}"))
    if len(raw) > MAX_DIGITS:
        raise HeaderError(T(f"{what} 超过 {MAX_DIGITS} 位", f"{what} has more than {MAX_DIGITS} digits"))
    if any(c < 0x30 or c > 0x39 for c in raw):
        raise HeaderError(T(f"{what} 必须为十进制数字", f"{what} must be decimal digits"))
    if len(raw) > 1 and raw[0] == 0x30:
        raise HeaderError(T(f"{what} 不得有前导零", f"{what} must not have leading zeros"))
    return int(raw)


def _line_at(
    raw: bytes, start: int, max_len: int, *, allow_eof: bool
) -> tuple[bytes, int] | None:
    """从 ``start`` 取一行（不含 LF），返回 ``(行字节, 下一行起始偏移)``。

    行长度超过 ``max_len`` 时返回 ``None``。``allow_eof`` 为真时，
    文件恰好在该行结束（没有 LF）也算合法。
    """
    chunk = raw[start:start + max_len]
    nl = chunk.find(b"\n")
    if nl >= 0:
        return chunk[:nl], start + nl + 1
    if allow_eof and len(raw) - start <= max_len:
        return chunk, len(raw)
    return None


def sniff(raw: bytes) -> Header | None:
    """识别并解析文件头。

    返回 ``Header`` 表示合法头部；返回 ``None`` 表示不是 .ham 文件；
    魔数出现但头部不合规范时抛出 ``HeaderError``。
    """
    pos = len(BOM) if raw.startswith(BOM) else 0

    if raw.startswith(SHEBANG, pos):
        got = _line_at(raw, pos, SHEBANG_MAX_BYTES, allow_eof=False)
        if got is None:
            # shebang 行超长或没有行尾，其后不可能再有头部。
            return None
        _, pos = got

    got = _line_at(raw, pos, HEADER_MAX_BYTES, allow_eof=True)
    if got is None:
        if raw.startswith(MAGIC, pos):
            raise HeaderError(T(f"头部行超过 {HEADER_MAX_BYTES} 字节", f"header line exceeds {HEADER_MAX_BYTES} bytes"))
        return None
    line, body_offset = got

    if line.startswith(LAUNCHER_MAGIC):
        launcher = True
        rest = line[len(LAUNCHER_MAGIC):]
    elif line.startswith(MAGIC):
        launcher = False
        rest = line[len(MAGIC):]
    else:
        return None

    if not rest or rest[0] != SPACE:
        raise HeaderError(T("魔数后必须紧跟一个空格", "the magic number must be followed by one space"))

    version = rest[1:].rstrip(b" \t\r")
    parts = version.split(b".")
    if len(parts) != 2:
        raise HeaderError(T("版本号必须形如 <major>.<minor>", "version must look like <major>.<minor>"))

    major = _parse_component(parts[0], "major")
    minor = _parse_component(parts[1], "minor")
    return Header(major=major, minor=minor, body_offset=body_offset, launcher=launcher)


def ensure_supported(header: Header) -> Header:
    """dispatch 前的版本检查。不支持的世代必须显式失败。"""
    if header.major != SUPPORTED_MAJOR:
        raise UnsupportedVersionError(header)
    return header


def split_body(raw: bytes, header: Header) -> bytes:
    return raw[header.body_offset:]
