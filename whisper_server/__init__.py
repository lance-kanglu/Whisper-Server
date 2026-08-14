"""Whisper Server: a shared local speech-to-text HTTP service powered by faster-whisper."""

from .server import ServiceConfig, Transcriber, create_app

__version__ = "1.0.0"
__all__ = ["ServiceConfig", "Transcriber", "create_app", "__version__"]
