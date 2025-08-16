# server/app.py
from __future__ import annotations
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List
import logging

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware

# ----- Paths -----
REPO_ROOT = Path(__file__).resolve().parents[1]
WEB_DIR = REPO_ROOT / "web"
RUNS_DIR = REPO_ROOT / "runs"  # expected layout: runs/images, runs/json, runs/debug

IMAGES_DIR = RUNS_DIR / "images"
JSON_DIR = RUNS_DIR / "json"
BAK_DIR = JSON_DIR / ".bak"
MANIFEST = RUNS_DIR / "manifest.json"
BAK_DIR.mkdir(parents=True, exist_ok=True)


# Preferred layout (your current setup)
STATIC_DIR = WEB_DIR / "static"
INDEX_HTML = WEB_DIR / "index.html"

# ----- App -----
app = FastAPI(title="EduPage UI API")

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

# You don't need CORS if you serve frontend from the same origin, but it's harmless:
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
)

# Serve static: the processed files and the frontend
app.mount("/runs", StaticFiles(directory=str(RUNS_DIR), html=False), name="runs")
app.mount("/static", StaticFiles(directory=str(WEB_DIR), html=False), name="static")


# ----- Helpers -----
def _paired_items_fallback():
    images_dir = RUNS_DIR / "images"
    json_dir = RUNS_DIR / "json"
    items = []
    if images_dir.exists() and json_dir.exists():
        # match by stem
        imgs = {p.stem: p for p in images_dir.glob("*.*")}
        js = {p.stem: p for p in json_dir.glob("*.json")}
        for stem, ip in imgs.items():
            if stem in js:
                items.append(
                    {
                        "id": stem,
                        "image": ip.relative_to(RUNS_DIR).as_posix(),
                        "json": js[stem].relative_to(RUNS_DIR).as_posix(),
                    }
                )
    return {
        "items": sorted(items, key=lambda x: x["id"]),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def _page_paths(page_id: str) -> Dict[str, Path]:
    img = next((p for p in IMAGES_DIR.glob("*") if p.stem == page_id), None)
    jsn = JSON_DIR / f"{page_id}.json"
    if not img or not jsn.exists():
        raise FileNotFoundError(f"Pair not found for id '{page_id}'")
    return {"image": img, "json": jsn}


def _read_json(path: Path) -> Dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        raise HTTPException(
            status_code=400, detail=f"Invalid JSON file: {path.name}: {e}"
        )


def _backup_then_write(path: Path, data: Dict) -> None:
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    bak = BAK_DIR / f"{path.stem}-{ts}.json"
    try:
        # backup current if exists
        if path.exists():
            bak.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
        # write new
        path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to save JSON: {e}")


# ----- API -----
@app.get("/api/list")
def list_pages():
    if MANIFEST.exists():
        try:
            return json.loads(MANIFEST.read_text(encoding="utf-8"))
        except Exception as e:
            raise HTTPException(500, f"manifest read error: {e}")
    # fallback if manifest is missing/corrupt
    return _paired_items_fallback()


@app.get("/api/page/{page_id}")
def get_page(page_id: str):
    try:
        paths = _page_paths(page_id)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    data = _read_json(paths["json"])
    return {
        "id": page_id,
        "image": f"/runs/images/{paths['image'].name}",
        "json_path": f"/runs/json/{paths['json'].name}",
        "data": data,
    }


@app.post("/api/page/{page_id}")
async def save_page(page_id: str, request: Request):
    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Body must be valid JSON.")
    try:
        paths = _page_paths(page_id)
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))

    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Top-level JSON must be an object.")

    _backup_then_write(paths["json"], payload)
    return {"ok": True, "saved": f"/runs/json/{paths['json'].name}"}


# ----- Frontend: serve the HTML at root -----
@app.get("/", response_class=HTMLResponse)
def root():
    index = WEB_DIR / "index.html"
    if not index.exists():
        return HTMLResponse(
            "<h1>Web UI not found</h1><p>Create web/index.html</p>", status_code=200
        )
    return HTMLResponse(index.read_text(encoding="utf-8"))
