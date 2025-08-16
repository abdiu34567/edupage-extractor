# edupage/config.py
import os
from pathlib import Path
import logging

DEFAULT_IMAGE = "examples/01-009.jpg"

# Stable, import-time paths only
PROJECT_DIR = Path(__file__).resolve().parents[1]
JOBS_DIR = PROJECT_DIR / "jobs"

# Default log level (can be overridden by CLI)
DEBUG_LEVEL = logging.DEBUG


def get_api_key() -> str:
    return os.getenv("GEMINI_API_KEY", "")


API_KEY = get_api_key()  # convenience; script still prefers os.getenv first
