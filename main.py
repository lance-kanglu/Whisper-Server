"""Compatibility entry point: `python main.py --help` / `python main.py --model small`."""

import sys

from whisper_server.main import main

if __name__ == "__main__":
    sys.exit(main())
