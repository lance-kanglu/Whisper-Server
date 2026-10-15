"""中文帮助版面: 选项规格与帮助渲染共用同一份定义, 参数解析交给 argparse。

折行按显示宽度计算 (CJK 记 2 列), 英文标识符不会被从中间劈开, 右括号与中文
标点不另起一行; 版面为: 用法 → 简介 → 选项 (选项可按分组加小标题)。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

#: 帮助折行宽度, 比 80 列窄 2 列, 留出终端自动折行的余量
HELP_WIDTH = 78

#: 需要按 2 列计算的区段 (CJK、全角形式、假名、韩文、emoji 与 CJK 扩展区)
_WIDE_RANGES: tuple[tuple[int, int], ...] = (
    (0x1100, 0x115F),
    (0x2E80, 0x303E),
    (0x3041, 0x33FF),
    (0x3400, 0x4DBF),
    (0x4E00, 0x9FFF),
    (0xA000, 0xA4CF),
    (0xAC00, 0xD7A3),
    (0xF900, 0xFAFF),
    (0xFE30, 0xFE6F),
    (0xFF00, 0xFF60),
    (0xFFE0, 0xFFE6),
    (0x1F300, 0x1F64F),
    (0x20000, 0x3FFFD),
)

#: 不另起一行的收尾字符 (中文标点、右括号与右引号)
_CLOSING_PUNCTUATION = "，。、；：！？)）》」』"

#: `-v` / `--version` 与 `-h` / `--help` 的说明, 各命令共用
HELP_VERSION = "打印版本信息"
HELP_HELP = "显示帮助信息"


@dataclass(frozen=True)
class Option:
    """一个命令行选项: 解析 (argparse) 与帮助渲染共用同一份定义。"""

    long: str
    help: str
    short: str = ""
    #: store (取值) 或 store_true (开关) 或 version / help (内置动作)
    action: str = "store"
    #: 帮助里分组用的小标题; 留空则归入最前面的选项列表
    group: str = ""
    #: argparse 的缺省值
    default: Any = ""
    #: 帮助里显示的缺省值; 留空则由 default 推导 (开关与 None / 空串不显示)
    default_label: str = ""

    @property
    def dest(self) -> str:
        """argparse 的目标属性名: 长选项去掉横线后把 - 换成 _。"""
        return self.long.lstrip("-").replace("-", "_")

    def names(self) -> tuple[str, ...]:
        """注册到 argparse 的选项名 (短选项在前)。"""
        return (self.short, self.long) if self.short else (self.long,)

    def label(self) -> str:
        """帮助里的选项行: `-i, --input` 或 `--host`。"""
        return f"{self.short}, {self.long}" if self.short else self.long

    def help_line(self) -> str:
        """帮助说明, 末尾自动补上缺省值, 免得文案与参数两处漂移。"""
        label = self.default_label or _derive_default_label(self.action, self.default)
        return f"{self.help} (默认 {label})" if label else self.help


def _derive_default_label(action: str, default: Any) -> str:
    """由缺省值推导帮助里的 `(默认 …)`: 开关与没有缺省值的选项不显示。"""
    if action != "store" or default is None or default == "":
        return ""
    return str(default)


def char_width(char: str) -> int:
    """单个字符的显示宽度 (全角 2 列, 其余 1 列)。"""
    code = ord(char)
    for start, end in _WIDE_RANGES:
        if start <= code <= end:
            return 2
    return 1


def display_width(text: str) -> int:
    """整段文本的显示宽度。"""
    return sum(char_width(char) for char in text)


def is_closing_punctuation(char: str) -> bool:
    """是否是「不另起一行」的收尾字符。"""
    return char in _CLOSING_PUNCTUATION


def wrap(text: str, indent: str, width: int = HELP_WIDTH) -> list[str]:
    """按显示宽度贪心折行并加上缩进, 返回若干行。"""
    available = max(width - display_width(indent), 16)
    lines: list[str] = []
    current = ""
    current_width = 0
    for chunk in _split_chunks(text):
        chunk_width = display_width(chunk)
        whitespace = chunk.isspace()
        # 行尾不收标点: 宁可稍微超宽, 也不要把右括号、句号甩到下一行开头
        breakable = not is_closing_punctuation(chunk[0])
        if current_width + chunk_width > available and current and breakable:
            lines.append(current.rstrip())
            current = ""
            current_width = 0
            if whitespace:
                continue
        current += chunk
        current_width += chunk_width
    if current.rstrip():
        lines.append(current.rstrip())
    return [f"{indent}{line}" for line in lines]


def format_help(prog: str, about: str, options: Sequence[Option]) -> str:
    """渲染帮助: 用法 → 简介 → 选项 (带分组小标题)。"""
    lines = [f"用法：{prog} [选项]", ""]
    lines += wrap(about, "  ")
    lines += ["", "选项："]
    current_group = ""
    for option in options:
        if option.group and option.group != current_group:
            current_group = option.group
            lines += ["", f"{current_group}："]
        lines.append(f"  {option.label()}")
        lines += wrap(option.help_line(), "      ")
    return "\n".join(lines)


def _split_chunks(text: str) -> list[str]:
    """把文本切成折行单元: 空白各自成块, 全角字符各自成块, 连续半角成一块。"""
    chunks: list[str] = []
    run = ""
    for char in text:
        if char.isspace() or char_width(char) == 2:
            if run:
                chunks.append(run)
                run = ""
            chunks.append(char)
        else:
            run += char
    if run:
        chunks.append(run)
    return chunks
