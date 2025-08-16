# edupage/utils/io.py
import json
import cv2
import numpy as np
from pathlib import Path
from typing import Callable, Union
from PIL import Image


def dump_json(debug_dir: Path, name: str, obj) -> Path:
    path = debug_dir / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    return path


def dump_text(debug_dir: Path, name: str, text: str) -> Path:
    path = debug_dir / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def dump_image(debug_dir: Path, name: str, img: Union[Image.Image, np.ndarray]) -> Path:
    out_path = debug_dir / name
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(img, Image.Image):
        img = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)
    ok, buf = cv2.imencode(".png" if out_path.suffix == "" else out_path.suffix, img)
    if ok:
        buf.tofile(str(out_path))
    return out_path


def save_overlay(debug_dir: Path, image_path: str, name: str, draw_fn: Callable):
    # gated by caller's log level if needed; here we just save if image opens
    img = cv2.imdecode(np.fromfile(image_path, dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return None
    out = draw_fn(img.copy())
    out_path = debug_dir / f"{name}.png"
    cv2.imencode(".png", out)[1].tofile(str(out_path))
    return out_path
