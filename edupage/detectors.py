# edupage/detectors.py (Simplified)
from __future__ import annotations
from pathlib import Path
from typing import Dict, Any, List, Optional, Literal
import cv2
import numpy as np
import logging
import logging as log
from pyzbar.pyzbar import decode

from .border_rules import detect_bordered_regions
from .utils.io import dump_json
from .horizontal_rules import detect_horizontal_lines
from .vertical_rules import detect_vertical_separators


def find_qr_code_robustly(image: np.ndarray) -> bool:
    """
    Attempts to find a QR code using several image preprocessing techniques.
    Returns True if a code is found in any version of the image.
    """
    if image is None:
        return False

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

    # --- Create several enhanced versions of the image to test ---
    # 1. The original grayscale image.
    # 2. A version with enhanced contrast.
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    contrast_enhanced = clahe.apply(gray)
    # 3. A pure black-and-white (binarized) version.
    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

    # --- List of candidate images to check ---
    images_to_try = [gray, contrast_enhanced, binary]

    # --- Loop through the candidates and try to find a QR code ---
    for img_variant in images_to_try:
        if len(decode(img_variant)) > 0:
            # Success! A QR code was found in one of the versions.
            return True

    # If the loop finishes, no QR code was found in any version.
    return False


def run_detectors(
    image_path: str,
    debug_dir: Optional[Path | str] = None,
    # You can remove h_min_width_pct since your preferred function handles filtering
) -> Dict[str, Any]:
    """
    Detects all significant page features using a unified, efficient pipeline.
    """
    img_color = cv2.imdecode(np.fromfile(image_path, dtype=np.uint8), cv2.IMREAD_COLOR)
    if img_color is None:
        log.error("Failed to read image at %s", image_path)
        return {"horizontal_lines": [], "vertical_lines": [], "bordered_regions": []}

    img_gray = cv2.cvtColor(img_color, cv2.COLOR_BGR2GRAY)

    bordered_regions = detect_bordered_regions(image_path, log=log)
    _, h_details = detect_horizontal_lines(
        img_gray, bordered_regions, debug_dir=debug_dir
    )
    v_details = detect_vertical_separators(img_color, debug_dir=debug_dir)

    out = {
        "horizontal_lines": h_details,
        "vertical_lines": v_details,
        "bordered_regions": bordered_regions,
    }

    if debug_dir:
        dump_json(Path(debug_dir), "all_detected_lines.json", out)

    return out
