"""Whisper Server: 共享的本地语音转文字 HTTP 服务 (基于 faster-whisper)。"""

from __future__ import annotations

import tomllib
from importlib import import_module
from importlib.metadata import PackageNotFoundError, metadata, version
from pathlib import Path
from typing import Any

#: 安装元数据里的项目名 (pyproject.toml 的 [project].name)
PROJECT_NAME = "Whisper-Server"

#: 公开接口的惰性导出表: 免得 --help / --version 也要拉起 fastapi 与 ctranslate2
_LAZY_EXPORTS = {
    "ServiceConfig": "server",
    "Transcriber": "server",
    "create_app": "server",
    "load_transcriber": "server",
}

__all__ = [
    "DISPLAY_NAME",
    "DISPLAY_VERSION",
    "ServiceConfig",
    "Transcriber",
    "VERSION",
    "__version__",
    "create_app",
    "load_transcriber",
]


def _pyproject_field(field: str) -> str | None:
    """未安装时退回源码目录里的 pyproject.toml, 免得版本号与展示名写第二份。"""
    pyproject = Path(__file__).resolve().parent.parent / "pyproject.toml"
    try:
        with pyproject.open("rb") as file:
            data = tomllib.load(file)
        return str(data["project"][field])
    except (OSError, KeyError, tomllib.TOMLDecodeError):
        return None


def _resolve_version() -> str:
    """版本号以 pyproject.toml 为单一来源, 优先读安装元数据。"""
    try:
        return version(PROJECT_NAME)
    except PackageNotFoundError:
        return _pyproject_field("version") or "0.0.0"


def _resolve_display_name() -> str:
    """展示名以 pyproject.toml 的 [project].name 为单一来源, 优先读安装元数据。"""
    try:
        name = metadata(PROJECT_NAME)["Name"]
    except PackageNotFoundError:
        name = None
    return name or _pyproject_field("name") or PROJECT_NAME


def short_version(value: str) -> str:
    """README 写法: 加 v 前缀并省略末位 0 (1.2.0 → v1.2, 1.0.0 → v1)。"""
    parts = value.split(".")
    while len(parts) > 1 and parts[-1] == "0":
        parts.pop()
    return "v" + ".".join(parts)


VERSION = _resolve_version()
__version__ = VERSION
DISPLAY_NAME = _resolve_display_name()
DISPLAY_VERSION = short_version(VERSION)


def __getattr__(name: str) -> Any:
    """按需导入公开接口 (PEP 562), 保持 `from whisper_server import create_app` 可用。"""
    module_name = _LAZY_EXPORTS.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(f".{module_name}", __name__), name)
    globals()[name] = value
    return value
