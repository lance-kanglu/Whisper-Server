"""faster-whisper model wrapper + FastAPI application for Whisper Server."""

from __future__ import annotations

import logging
import os
import sysconfig
import tempfile
import threading
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from faster_whisper import WhisperModel

# 版本号以 pyproject.toml 为单一来源, 由包的 __init__ 读出 (见 whisper_server/__init__.py)
from . import VERSION

logger = logging.getLogger("whisper_server")


def _ensure_nvidia_dlls_on_path() -> None:
    """Prepend pip-installed NVIDIA runtime DLL dirs to PATH.

    ctranslate2's CUDA backend loads cublas64_12.dll / cudnn64_*.dll at runtime.
    On machines without a full CUDA Toolkit install, these come from the
    nvidia-cublas-cu12 / nvidia-cudnn-cu12 wheels (optional `gpu` dependency
    group); without them on PATH, inference fails with
    "Library cublas64_12.dll is not found".
    """
    site_packages = Path(sysconfig.get_paths()["purelib"])  # <venv>/Lib/site-packages
    candidates = [
        site_packages / "nvidia" / "cublas" / "bin",
        site_packages / "nvidia" / "cudnn" / "bin",
        site_packages / "nvidia" / "cuda_nvrtc" / "bin",
    ]
    existing = os.environ.get("PATH", "")
    parts = [str(p) for p in candidates if p.is_dir() and str(p) not in existing]
    if parts:
        os.environ["PATH"] = os.pathsep.join(parts) + os.pathsep + existing
        logger.debug("Added NVIDIA DLL dirs to PATH: %s", ", ".join(parts))


@dataclass
class ServiceConfig:
    """Server-side configuration; most fields are CLI-settable."""

    model: str = "small"
    device: str = "auto"  # auto | cpu | cuda
    device_index: int = 0
    compute_type: str = "auto"  # auto | int8 | float16 | float32 | ...
    cpu_threads: int = 0  # 0 = let faster-whisper decide
    num_workers: int = 1
    download_root: str | None = None  # model cache dir; None = HF default cache
    local_files_only: bool = False
    language: str | None = None  # None = auto-detect per request
    beam_size: int = 5
    vad_filter: bool = True


class Transcriber:
    """Holds one Whisper model in memory and serializes access to it.

    faster-whisper models are not thread-safe, so concurrent requests are
    queued behind a lock. This is intentional: the whole point of the service
    is that the model is loaded once and shared by every client app.
    """

    def __init__(self, config: ServiceConfig):
        _ensure_nvidia_dlls_on_path()
        self.config = config
        self._lock = threading.Lock()
        self.model = WhisperModel(
            config.model,
            device=config.device,
            device_index=config.device_index,
            compute_type=config.compute_type,
            cpu_threads=config.cpu_threads,
            num_workers=config.num_workers,
            download_root=config.download_root,
            local_files_only=config.local_files_only,
        )

    def describe(self) -> dict:
        cfg = self.config
        return {
            "model": cfg.model,
            "device": cfg.device,
            "device_index": cfg.device_index,
            "compute_type": cfg.compute_type,
            "cpu_threads": cfg.cpu_threads,
            "num_workers": cfg.num_workers,
            "download_root": cfg.download_root,
            "language": cfg.language,
            "beam_size": cfg.beam_size,
            "vad_filter": cfg.vad_filter,
        }

    def transcribe(
        self,
        audio_path: str,
        *,
        language: str | None = None,
        task: str = "transcribe",
        beam_size: int | None = None,
        vad_filter: bool | None = None,
        initial_prompt: str | None = None,
        word_timestamps: bool = False,
    ) -> dict:
        if language is None:
            language = self.config.language
        if beam_size is None:
            beam_size = self.config.beam_size
        if vad_filter is None:
            vad_filter = self.config.vad_filter

        kwargs: dict = {
            "language": language,
            "task": task,
            "beam_size": beam_size,
            "vad_filter": vad_filter,
            "word_timestamps": word_timestamps,
        }
        if initial_prompt:
            kwargs["initial_prompt"] = initial_prompt

        with self._lock:
            segments, info = self.model.transcribe(audio_path, **kwargs)

            raw_texts: list[str] = []
            segment_items: list[dict] = []
            for segment in segments:
                raw_texts.append(segment.text)
                item = {
                    "id": segment.id,
                    "start": round(segment.start, 3),
                    "end": round(segment.end, 3),
                    "text": segment.text.strip(),
                }
                if word_timestamps and segment.words:
                    item["words"] = [
                        {
                            "word": word.word,
                            "start": round(word.start, 3),
                            "end": round(word.end, 3),
                        }
                        for word in segment.words
                    ]
                segment_items.append(item)

        return {
            "text": "".join(raw_texts).strip(),
            "language": info.language,
            "language_probability": round(info.language_probability, 4),
            "duration": round(info.duration, 3),
            "segments": segment_items,
        }


def list_cached_models() -> list[str]:
    """List model repo ids present in the local Hugging Face cache."""
    cache_dir = os.environ.get("HF_HOME") or str(Path.home() / ".cache" / "huggingface")
    hub = Path(cache_dir) / "hub"
    if not hub.is_dir():
        return []
    names: list[str] = []
    for entry in hub.iterdir():
        if entry.is_dir() and entry.name.startswith("models--"):
            names.append(entry.name[len("models--"):].replace("--", "/"))
    return sorted(names)


def load_transcriber(config: ServiceConfig) -> Transcriber:
    """Load the model, logging progress around it.

    The CLI calls this before uvicorn starts, so that a bad --model / --device /
    --compute-type combination fails fast with a clean message instead of a
    traceback from inside the server; create_app reuses the same entry point.
    """
    logger.info(
        "Loading Whisper model %r (device=%s, compute_type=%s) ...",
        config.model,
        config.device,
        config.compute_type,
    )
    transcriber = Transcriber(config)
    logger.info("Model %r ready.", config.model)
    return transcriber


def create_app(config: ServiceConfig, transcriber: Transcriber | None = None) -> FastAPI:
    """Build the FastAPI app; pass an already loaded transcriber to skip loading it again."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if transcriber is not None:
            app.state.transcriber = transcriber
        else:
            app.state.transcriber = load_transcriber(config)
        yield

    app = FastAPI(
        title="Whisper Server",
        description="Shared local speech-to-text service (faster-whisper backend).",
        version=VERSION,
        lifespan=lifespan,
    )
    # Local service shared by several apps (some may run in a browser).
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/", tags=["info"])
    def index() -> dict:
        transcriber = getattr(app.state, "transcriber", None)
        return {
            "service": "Whisper Server",
            "version": VERSION,
            "backend": "faster-whisper",
            "endpoints": [
                "GET  /health    - health check",
                "GET  /models    - configured + locally cached models",
                "POST /transcribe - transcribe an uploaded audio file",
                "GET  /docs      - interactive API docs (Swagger UI)",
            ],
            "transcriber": transcriber.describe() if transcriber else None,
        }

    @app.get("/health", tags=["info"])
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/models", tags=["info"])
    def models() -> dict:
        return {"configured": config.model, "cached": list_cached_models()}

    @app.post("/transcribe", tags=["transcription"])
    def transcribe(
        file: UploadFile = File(
            ..., description="Audio file: wav, mp3, m4a, flac, ogg, webm, mp4, ..."
        ),
        language: str | None = Form(
            None, description="Override detected language, e.g. zh, en, ja (default: auto-detect)"
        ),
        task: str = Form(
            "transcribe",
            description="'transcribe' (keep language) or 'translate' (to English)",
        ),
        beam_size: int | None = Form(None, description="Beam size (default: server setting)"),
        vad_filter: bool | None = Form(
            None, description="Voice-activity-detection filter (default: server setting)"
        ),
        initial_prompt: str | None = Form(None, description="Contextual prompt to guide decoding"),
        word_timestamps: bool = Form(False, description="Include per-word timestamps"),
    ) -> dict:
        if task not in ("transcribe", "translate"):
            raise HTTPException(status_code=422, detail="task must be 'transcribe' or 'translate'")

        transcriber: Transcriber = app.state.transcriber

        suffix = Path(file.filename or "").suffix.lower() or ".audio"
        tmp_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                tmp.write(file.file.read())
                tmp_path = tmp.name
            return transcriber.transcribe(
                tmp_path,
                language=language,
                task=task,
                beam_size=beam_size,
                vad_filter=vad_filter,
                initial_prompt=initial_prompt,
                word_timestamps=word_timestamps,
            )
        except HTTPException:
            raise
        except Exception as exc:
            logger.exception("Transcription failed")
            raise HTTPException(status_code=400, detail=f"Transcription failed: {exc}") from exc
        finally:
            if tmp_path:
                Path(tmp_path).unlink(missing_ok=True)

    return app
