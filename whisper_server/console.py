"""控制台输出: Windows 下统一走 WriteConsoleW, 避免中文在非 UTF-8 代码页的
控制台里变成乱码; 重定向到文件或管道时退回 UTF-8 字节流。

输出前先探测 stdout / stderr 是不是真实控制台, 并尽力打开 VT 序列支持;
不支持 VT 的控制台与重定向输出一律剥掉 ANSI 转义, 单独的 LF 补成 CRLF。
"""

from __future__ import annotations

import sys
from typing import Any

#: GetStdHandle 的流编号 (无符号写法)
STD_OUTPUT_HANDLE = 0xFFFF_FFF5
STD_ERROR_HANDLE = 0xFFFF_FFF4
#: SetConsoleMode 的虚拟终端处理标志
ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004
#: WriteConsoleW 单次写入的最大 UTF-16 码元数
_CHUNK = 4096

_OUT = "out"
_ERR = "err"
_IS_WINDOWS = sys.platform == "win32"

if _IS_WINDOWS:
    import ctypes
    from ctypes import wintypes

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.GetStdHandle.argtypes = [wintypes.DWORD]
    _kernel32.GetStdHandle.restype = wintypes.HANDLE
    _kernel32.GetConsoleMode.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    _kernel32.GetConsoleMode.restype = wintypes.BOOL
    _kernel32.SetConsoleMode.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    _kernel32.SetConsoleMode.restype = wintypes.BOOL
    _kernel32.WriteConsoleW.argtypes = [
        wintypes.HANDLE,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.c_void_p,
    ]
    _kernel32.WriteConsoleW.restype = wintypes.BOOL


class _Target:
    """一条输出流的探测结果。"""

    __slots__ = ("handle", "is_console", "vt")

    def __init__(self, handle: Any = None, is_console: bool = False, vt: bool = False) -> None:
        self.handle = handle
        self.is_console = is_console
        self.vt = vt


_probed: dict[str, _Target] = {}


def init() -> None:
    """初始化控制台: 探测 stdout 与 stderr, 并尽力打开 VT 序列支持。"""
    for name in (_OUT, _ERR):
        _probed[name] = _probe(name)


def write(text: str) -> None:
    """按探测结果输出一段文本 (不补换行)。"""
    text = _to_crlf(text)
    target = _state(_OUT)
    if target.is_console:
        _write_console(target.handle, text if target.vt else _strip_ansi(text))
        return
    _write_bytes(_OUT, _strip_ansi(text))


def println(text: str = "") -> None:
    """输出一行 (自动补 CRLF)。"""
    write(text + "\n")


def error(text: str) -> None:
    """以红色输出一条错误信息 (走 stderr)。"""
    text = _to_crlf(f"\x1b[31m{text}\x1b[0m\n")
    target = _state(_ERR)
    if target.is_console:
        _write_console(target.handle, text if target.vt else _strip_ansi(text))
        return
    _write_bytes(_ERR, _strip_ansi(text))


def _std_handle(stream: str) -> Any:
    """取标准流的系统句柄 (非 Windows 返回 None)。"""
    if not _IS_WINDOWS:
        return None
    number = STD_OUTPUT_HANDLE if stream == _OUT else STD_ERROR_HANDLE
    return _kernel32.GetStdHandle(number)


def _probe(stream: str) -> _Target:
    """探测一条输出流: GetConsoleMode 失败即视为已重定向。"""
    if not _IS_WINDOWS:
        return _Target()
    handle = _std_handle(stream)
    mode = wintypes.DWORD(0)
    if not _kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
        return _Target(handle, False, False)
    vt = bool(_kernel32.SetConsoleMode(handle, mode.value | ENABLE_VIRTUAL_TERMINAL_PROCESSING))
    return _Target(handle, True, vt)


def _state(stream: str) -> _Target:
    """取流状态; init() 未调用过时按需探测。"""
    if stream not in _probed:
        _probed[stream] = _probe(stream)
    return _probed[stream]


def _write_console(handle: Any, text: str) -> None:
    """走 WriteConsoleW 宽字符 API, 绕过控制台代码页。"""
    data = text.encode("utf-16-le")
    units = len(data) // 2
    buffer = (ctypes.c_char * len(data)).from_buffer_copy(data)
    written = wintypes.DWORD(0)
    start = 0
    while start < units:
        end = min(start + _CHUNK, units)
        # 不要把代理对拆到两个分片里
        if end < units:
            last = int.from_bytes(buffer[(end - 1) * 2 : end * 2], "little")
            if 0xD800 <= last < 0xDC00:
                end -= 1
        if end == start:
            end = min(start + _CHUNK, units)
        _kernel32.WriteConsoleW(
            handle,
            ctypes.cast(ctypes.byref(buffer, start * 2), ctypes.c_void_p),
            end - start,
            ctypes.byref(written),
            None,
        )
        start = end


def _write_bytes(stream: str, text: str) -> None:
    """重定向到文件或管道: 按 UTF-8 写字节流并 flush。"""
    fallback = sys.stdout if stream == _OUT else sys.stderr
    raw = getattr(fallback, "buffer", None)
    try:
        if raw is not None:
            raw.write(text.encode("utf-8"))
            raw.flush()
        else:
            fallback.write(text)
            fallback.flush()
    except (OSError, ValueError):
        pass


def _to_crlf(text: str) -> str:
    """把单独的 LF 统一成 CRLF: Windows 控制台只写 LF 不会回到行首。"""
    if "\n" not in text:
        return text
    out: list[str] = []
    previous = "\0"
    for char in text:
        if char == "\n" and previous != "\r":
            out.append("\r")
        out.append(char)
        previous = char
    return "".join(out)


def _strip_ansi(text: str) -> str:
    """去掉 ANSI 转义序列, 供不支持 VT 的控制台与重定向输出使用。"""
    if "\x1b" not in text:
        return text
    out: list[str] = []
    index = 0
    while index < len(text):
        char = text[index]
        if char == "\x1b" and text.startswith("[", index + 1):
            index += 2
            while index < len(text):
                following = text[index]
                index += 1
                if following.isascii() and following.isalpha():
                    break
            continue
        out.append(char)
        index += 1
    return "".join(out)
