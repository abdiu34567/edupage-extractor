# scripts/rebuild_manifest.py
import json, os
from pathlib import Path
from datetime import datetime, timezone

RUNS = Path("runs")
IMG = RUNS / "images"
JSN = RUNS / "json"
MAN = RUNS / "manifest.json"


def znow():
    return (
        datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    )


def main():
    items = {}
    for p in IMG.glob("*.*"):
        stem = p.stem
        # prefer .json with same stem
        q = JSN / f"{stem}.json"
        if q.exists():
            items[stem] = {
                "id": stem,
                "image": f"images/{p.name}",
                "json": f"json/{q.name}",
            }

    payload = {
        "items": sorted(items.values(), key=lambda d: d["id"]),
        "generated_at": znow(),
    }
    tmp = MAN.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, MAN)
    print(f"Manifest rebuilt: {MAN}")


if __name__ == "__main__":
    main()
