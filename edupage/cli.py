import os
from dotenv import load_dotenv

from pathlib import Path

load_dotenv(dotenv_path=Path(__file__).resolve().parent.parent / ".env")


import argparse, logging
from pathlib import Path
from . import config
from .utils.logging_setup import get_logger
from .pipeline import run


def main():
    p = argparse.ArgumentParser(description="EduPage extractor")
    p.add_argument("--image", "-i", default=config.DEFAULT_IMAGE)
    p.add_argument("--out", "-o", default=str(config.JOBS_DIR))
    p.add_argument("--api-key", default=config.API_KEY)
    p.add_argument(
        "--debug-level", default="DEBUG", choices=["DEBUG", "INFO", "WARNING", "ERROR"]
    )
    args = p.parse_args()

    api_key = args.api_key or os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise SystemExit("Set GEMINI_API_KEY or pass --api-key")
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    level = getattr(logging, args.debug_level.upper(), logging.DEBUG)
    log = get_logger("edu.debug", config.DEBUG_DIR, level)
    paths = run(image_path=args.image, out_dir=out_dir, api_key=api_key, log=log)
    print("Saved:", paths["json"])


if __name__ == "__main__":
    main()
