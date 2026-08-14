"""Allow `python -m whisper_server` to start the service."""

import sys

from .main import main

if __name__ == "__main__":
    sys.exit(main())
