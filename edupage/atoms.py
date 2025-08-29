# edupage/atoms.py
import os, re, json
import cv2
import numpy as np

from .border_rules import detect_bordered_regions
from .utils.io import dump_json, save_overlay


## ---- Handles the boardering ------
def to_atoms(image_path: str, api_key_or_pool, debug_dir, log):
    log.info("atoms: generating border-only atoms")
    import time

    t0 = time.perf_counter()

    img_color = cv2.imdecode(np.fromfile(image_path, dtype=np.uint8), cv2.IMREAD_COLOR)
    if img_color is None:
        raise FileNotFoundError(f"Could not read image at {image_path}")
    img_h, img_w = img_color.shape[:2]

    # We now ONLY detect bordered regions. No more separator detection in Python.
    bordered_regions = detect_bordered_regions(image_path, log=log)

    # Visual debugging now only shows the detected border
    def _draw_final(img_to_draw):
        for b in bordered_regions:
            cv2.rectangle(
                img_to_draw, (b[0], b[1]), (b[2], b[3]), (255, 0, 0), 3
            )  # Blue
        return img_to_draw

    save_overlay(debug_dir, image_path, "02d_detections_final.png", _draw_final)

    atoms = {
        "image_name": os.path.basename(image_path),
        "image_size": {"width": img_w, "height": img_h},
        "layout_elements": {
            "bordered_regions": bordered_regions,
        },
    }

    dur = (time.perf_counter() - t0) * 1000
    log.info(
        "atoms: found %d regions (%.1f ms)",
        len(bordered_regions),
        dur,
    )
    dump_json(debug_dir, "04_atoms", atoms)
    return atoms
