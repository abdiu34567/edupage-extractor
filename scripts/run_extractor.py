# scripts/run_extractor.py
import sys
from pathlib import Path
import os
import argparse
import logging
from datetime import datetime

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from dotenv import load_dotenv

DOTENV_PATH = REPO_ROOT / ".env"
load_dotenv(DOTENV_PATH, override=False)

from edupage import config
from edupage.utils.logging_setup import get_logger
from edupage.pipeline import run
from edupage.llm_pool import GeminiKeyPool


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument(
        "--debug-level", default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR"]
    )
    parser.add_argument(
        "--api-key", help="Gemini API key (optional, falls back to .env)"
    )
    args = parser.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    # DEBUG DIR: runs/debug/<stem>-<timestamp>
    stem = Path(args.image).stem
    run_id = f"{stem}-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    debug_dir = out_dir / "debug" / run_id
    debug_dir.mkdir(parents=True, exist_ok=True)

    level = getattr(logging, args.debug_level.upper(), logging.INFO)
    logger = get_logger(name="run_extractor", debug_dir=debug_dir, level=level)

    # Key pool (unchanged logic)
    if args.api_key:
        pool = GeminiKeyPool([args.api_key], per_key_cooldown=0, cycle_pause_secs=0)
    else:
        pool = GeminiKeyPool.from_env(
            env_multi="GEMINI_API_KEYS",
            env_single="GEMINI_API_KEY",
            per_key_cooldown=float(os.getenv("PER_KEY_COOLDOWN", 60)),
            cycle_pause_secs=float(os.getenv("CYCLE_PAUSE_SECS", 300)),
        )

    paths = run(
        image_path=args.image,
        out_dir=out_dir,  # pipeline writes images/, json/, manifest.json here
        api_key_or_pool=pool,
        log=logger,
        debug_dir=debug_dir,  # per-run artifacts go here
    )
    print("Saved:", paths["json"])


if __name__ == "__main__":
    main()
