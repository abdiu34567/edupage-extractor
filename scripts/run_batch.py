# scripts/run_batch.py
import sys, time, glob
from pathlib import Path
import os, argparse, logging
from datetime import datetime

# repo import
REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

# .env
from dotenv import load_dotenv

load_dotenv(REPO_ROOT / ".env", override=False)

from edupage.utils.logging_setup import get_logger
from edupage.pipeline import run
from edupage.llm_pool import GeminiKeyPool


def collect_images(images_patterns, dir_path):
    out = []
    if images_patterns:
        for pat in images_patterns:
            # Python expands the glob patterns itself (PowerShell won’t)
            out.extend(glob.glob(pat))
    if dir_path:
        d = Path(dir_path)
        out.extend([str(p) for p in d.glob("*.jpg")])
        out.extend([str(p) for p in d.glob("*.jpeg")])
        out.extend([str(p) for p in d.glob("*.png")])
    # unique + sort by filename
    uniq = sorted(set(out), key=lambda p: Path(p).name)
    return uniq


def main():
    ap = argparse.ArgumentParser(
        description="Batch extract multiple images with key rotation and cooldowns."
    )
    ap.add_argument(
        "--images", nargs="*", help="One or more glob patterns, e.g. examples/*.jpg"
    )
    ap.add_argument("--dir", help="Directory to scan for images (jpg/jpeg/png)")
    ap.add_argument(
        "--out",
        required=True,
        help="Output runs directory (will contain images/, json/, manifest.json)",
    )
    ap.add_argument(
        "--debug-level", default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR"]
    )
    ap.add_argument("--api-key", help="Single Gemini API key (overrides .env)")
    ap.add_argument(
        "--per-key-cooldown",
        type=float,
        default=float(os.getenv("PER_KEY_COOLDOWN", 0)),
        help="Seconds to wait before reusing the same key (default 0; rely on cycle pause instead)",
    )
    ap.add_argument(
        "--cycle-pause-secs",
        type=float,
        default=float(os.getenv("CYCLE_PAUSE_SECS", 300)),
        help="Seconds to sleep after using all keys once (default 300 = 5 min)",
    )
    ap.add_argument(
        "--sleep-between",
        type=float,
        default=0.0,
        help="Optional extra pause between individual requests (seconds). Default 0.",
    )

    args = ap.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    images = collect_images(args.images, args.dir)
    if not images:
        print("No images found. Use --images or --dir.")
        sys.exit(1)

    # One pool for the whole batch: this is what enables rotation + sleeping.
    if args.api_key:
        pool = GeminiKeyPool(
            [args.api_key],
            per_key_cooldown=args.per_key_cooldown,
            cycle_pause_secs=args.cycle_pause_secs,
        )
    else:
        pool = GeminiKeyPool.from_env(
            env_multi="GEMINI_API_KEYS",
            env_single="GEMINI_API_KEY",
            per_key_cooldown=args.per_key_cooldown,
            cycle_pause_secs=args.cycle_pause_secs,
        )

    level = getattr(logging, args.debug_level.upper(), logging.INFO)

    # scripts/run_batch.py
    print(f"Found {len(images)} images.")
    num_keys = len(pool)
    print(
        f"Pool: {num_keys} key(s), "
        f"per_key_cooldown={args.per_key_cooldown}s, "
        f"cycle_pause_secs={args.cycle_pause_secs}s"
    )

    for i, img in enumerate(images, start=1):
        stem = Path(img).stem
        run_id = f"{stem}-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
        debug_dir = out_dir / "debug" / run_id
        debug_dir.mkdir(parents=True, exist_ok=True)
        log = get_logger(name=f"batch.{stem}", debug_dir=debug_dir, level=level)

        log.info("processing [%d/%d]: %s", i, len(images), img)

        # Pass the *pool* (not a bare string) into pipeline.run.
        paths = run(
            image_path=img,
            out_dir=out_dir,
            api_key_or_pool=pool,
            log=log,
            debug_dir=debug_dir,
        )

        print(f"[{i}/{len(images)}] Saved:", paths["json"])

        # Optional extra pause between individual requests
        # Optional extra pause between individual requests (helps thermals)
        sleep_between = args.sleep_between
        if not sleep_between:
            env_val = os.getenv("SLEEP_BETWEEN_IMAGES", "")
            if env_val.strip():
                try:
                    sleep_between = float(env_val)
                except ValueError:
                    sleep_between = 0.0

        if sleep_between > 0:
            log.info("Cooling pause %.1fs between images", sleep_between)
            time.sleep(sleep_between)

    print("Done.")


if __name__ == "__main__":
    main()
