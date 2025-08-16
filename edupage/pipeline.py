# edupage/pipeline.py
from __future__ import annotations
import json, os, shutil, tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any, List, Optional

from .normalize import normalize_with_gemini
from .utils.io import dump_json


def _ensure_dirs(root: Path) -> Dict[str, Path]:
    root = Path(root)
    (root / "images").mkdir(parents=True, exist_ok=True)
    (root / "json").mkdir(parents=True, exist_ok=True)
    (root / "debug").mkdir(parents=True, exist_ok=True)
    return {
        "root": root,
        "images": root / "images",
        "json": root / "json",
        "debug": root / "debug",
    }


def _to_posix_rel(p: Path, base: Path) -> str:
    # robust relative with forward slashes on Windows
    rel = os.path.relpath(str(p), str(base))
    return Path(rel).as_posix()


def _read_manifest(path: Path) -> Dict[str, Any]:
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"items": [], "generated_at": ""}


def _atomic_write_json(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", delete=False, dir=path.parent
    ) as tf:
        json.dump(data, tf, ensure_ascii=False, indent=2)
        tmp_name = tf.name
    os.replace(tmp_name, path)


def _upsert_manifest_item(manifest: Dict[str, Any], item: Dict[str, str]) -> None:
    items: List[Dict[str, str]] = manifest.get("items", [])
    # replace or append by id
    for i, it in enumerate(items):
        if it.get("id") == item["id"]:
            items[i] = item
            break
    else:
        items.append(item)
    manifest["items"] = sorted(items, key=lambda x: x.get("id", ""))


def run(
    image_path: str,
    out_dir: Path,
    api_key_or_pool,  # str or GeminiKeyPool
    log,
    debug_dir: Path,
) -> Dict[str, Any]:
    """
    Normalize one page and update the standard layout:
      runs/
        images/<stem>.jpg
        json/<stem>.json
        manifest.json
        debug/<run-id>/*  (the caller decides run-id and passes debug_dir)
    """
    paths = _ensure_dirs(out_dir)
    images_dir = paths["images"]
    json_dir = paths["json"]
    root = paths["root"]

    # 1) Normalize with Gemini (pool or single key)
    data = normalize_with_gemini(
        image_path=image_path,
        api_key_or_pool=api_key_or_pool,
        debug_dir=debug_dir,
        log=log,
    )

    # 2) Copy image to images/<stem>.jpg (no timestamp)
    src_img = Path(image_path)
    stem = src_img.stem
    dst_img = images_dir / f"{stem}{src_img.suffix.lower()}"
    dst_img.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src_img, dst_img)

    # 3) Save JSON to json/<stem>.json (no timestamp)
    dst_json = json_dir / f"{stem}.json"
    dst_json.parent.mkdir(parents=True, exist_ok=True)
    dst_json.write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # 4) Update manifest.json atomically
    manifest_path = root / "manifest.json"
    manifest = _read_manifest(manifest_path)

    item = {
        "id": stem,
        "image": _to_posix_rel(dst_img, root),  # e.g., images/01-009.jpg
        "json": _to_posix_rel(dst_json, root),  # e.g., json/01-009.json
    }
    _upsert_manifest_item(manifest, item)
    manifest["generated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    _atomic_write_json(manifest_path, manifest)

    # 5) Debug copy of final JSON under debug dir (optional)
    dump_json(debug_dir, "final_json", data)

    log.info("wrote image=%s json=%s manifest=%s", dst_img, dst_json, manifest_path)
    return {
        "image": str(dst_img),
        "json": str(dst_json),
        "manifest": str(manifest_path),
    }
