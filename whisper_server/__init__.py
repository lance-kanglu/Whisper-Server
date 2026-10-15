"""Whisper Server: 共享的本地语音转文字 HTTP 服务 (基于 faster-whisper)。"""

from __future__ import annotations

import tomllib
from importlib import import_module
from importlib.metadata import PackageNotFoundError, version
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
    "ServiceConfig",
    "Transcriber",
    "VERSION",
    "__version__",
    "create_app",
    "load_transcriber",
]


def _version_from_pyproject() -> str | None:
    """未安装时退回源码目录里的 pyproject.toml, 免得版本号写第二份。"""
    pyproject = Path(__file__).resolve().parent.parent / "pyproject.toml"
    try:
        with pyproject.open("rb") as file:
            data = tomllib.load(file)
        return str(data["project"]["version"])
    except (OSError, KeyError, tomllib.TOMLDecodeError):
        return None


def _resolve_version() -> str:
    """版本号以 pyproject.toml 为单一来源, 优先读安装元数据。"""
    try:
        return version(PROJECT_NAME)
    except PackageNotFoundError:
        return _version_from_pyproject() or "0.0.0"


VERSION = _resolve_version()
__version__ = VERSION


def __getattr__(name: str) -> Any:
    """按需导入公开接口 (PEP 562), 保持 `from whisper_server import create_app` 可用。"""
    module_name = _LAZY_EXPORTS.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(f".{module_name}", __name__), name)
    globals()[name] = value
    return value
