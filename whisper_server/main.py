"""Command-line entry point: `whisper-server --host 0.0.0.0 --port 8000 --model small`."""

from __future__ import annotations

import argparse
import logging
import sys

import uvicorn

from .server import ServiceConfig, VERSION, create_app

logger = logging.getLogger("whisper_server")


def setup_logging(level: str) -> None:
    """Configure our own logger so model-loading progress is visible."""
    logger.setLevel(level.upper())
    handler = logging.StreamHandler()
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    )
    logger.addHandler(handler)
    logger.propagate = False


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="whisper-server",
        description=(
            "Local speech-to-text HTTP service powered by faster-whisper. "
            "One Whisper model is loaded once and shared by every client app "
            "on your machine (or LAN), so each app does not need to bundle Whisper."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )

    server = parser.add_argument_group("server")
    server.add_argument("--host", default="127.0.0.1",
                        help="Address to bind; use 0.0.0.0 to allow other devices on the LAN")
    server.add_argument("--port", type=int, default=8000, help="TCP port to listen on")
    server.add_argument("--log-level", default="info",
                        choices=["debug", "info", "warning", "error"], help="Log verbosity")

    model = parser.add_argument_group("model")
    model.add_argument("--model", default="small",
                       help=("Whisper model: tiny, base, small, medium, large-v3, distil-large-v3, "
                             "any Hugging Face repo id, or a local model directory"))
    model.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda"],
                       help="Device to run inference on")
    model.add_argument("--device-index", type=int, default=0,
                       help="GPU index when --device cuda")
    model.add_argument("--compute-type", default="auto",
                       help="Compute type: auto, int8, int8_float16, float16, float32, ...")
    model.add_argument("--cpu-threads", type=int, default=0,
                       help="Threads for CPU inference (0 = let faster-whisper decide)")
    model.add_argument("--num-workers", type=int, default=1,
                       help="Parallel decoding workers")
    model.add_argument("--model-dir", default=None, metavar="DIR",
                       help="Store/load models in DIR instead of the Hugging Face cache")
    model.add_argument("--offline", action="store_true",
                       help="Use only locally cached models; never download")

    transcribe = parser.add_argument_group("transcription defaults (per-request overrides available)")
    transcribe.add_argument("--language", default=None, metavar="LANG",
                            help="Force source language, e.g. zh, en, ja (default: auto-detect)")
    transcribe.add_argument("--beam-size", type=int, default=5, help="Decoding beam size")
    transcribe.add_argument("--no-vad", action="store_true",
                            help="Disable the voice-activity-detection filter")

    parser.add_argument("--version", action="version", version=f"whisper-server {VERSION}")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    setup_logging(args.log_level)

    config = ServiceConfig(
        model=args.model,
        device=args.device,
        device_index=args.device_index,
        compute_type=args.compute_type,
        cpu_threads=args.cpu_threads,
        num_workers=args.num_workers,
        download_root=args.model_dir,
        local_files_only=args.offline,
        language=args.language,
        beam_size=args.beam_size,
        vad_filter=not args.no_vad,
    )

    uvicorn.run(create_app(config), host=args.host, port=args.port, log_level=args.log_level)
    return 0


if __name__ == "__main__":
    sys.exit(main())
