import cv2
import numpy as np
import os
import argparse
from pathlib import Path
from typing import Optional, List, Dict, Any


def detect_vertical_separators(
    img: np.ndarray,
    debug_dir: Optional[Path | str] = None,
    *,
    min_height_pct: float = 0.2,
    min_aspect_ratio: float = 3.0,
) -> List[Dict[str, Any]]:
    h_img, w_img = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    _, thresh = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    kernel_len = max(10, h_img // 50)
    vert_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, kernel_len))
    temp_img = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, vert_kernel, iterations=1)

    contours, _ = cv2.findContours(temp_img, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    separators = []
    for c in contours:
        x, y, w, h = cv2.boundingRect(c)
        aspect_ratio = h / float(w)
        if h > h_img * min_height_pct and aspect_ratio > min_aspect_ratio:
            x_mid = x + w / 2
            if x_mid < w_img * 0.33:
                zone = "left"
            elif x_mid > w_img * 0.66:
                zone = "right"
            else:
                zone = "middle"
            separators.append(
                {
                    "x_mid": int(x_mid),
                    "y_start": y,
                    "y_end": y + h,
                    "height_px": h,
                    "height_pct": round(h / h_img * 100, 1),
                    "width_px": w,
                    "zone": zone,
                }
            )
    return separators


def draw_debug(img, separators):
    color_map = {"left": (255, 0, 255), "middle": (0, 255, 255), "right": (255, 128, 0)}
    for sep in separators:
        color = color_map[sep["zone"]]
        cv2.rectangle(
            img,
            (sep["x_mid"] - sep["width_px"] // 2, sep["y_start"]),
            (sep["x_mid"] + sep["width_px"] // 2, sep["y_end"]),
            color,
            2,
        )
    return img


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True, help="Directory with images")
    ap.add_argument("--ext", default=".jpg", help="Image extension filter")
    ap.add_argument("--debug-dir", help="Optional debug output directory")
    args = ap.parse_args()

    # Create the main debug directory if it doesn't exist
    if args.debug_dir:
        os.makedirs(args.debug_dir, exist_ok=True)

    for fname in os.listdir(args.dir):
        if fname.lower().endswith(args.ext.lower()):
            path = os.path.join(args.dir, fname)

            # 1. Load the image into the 'img' variable.
            img = cv2.imread(path)
            if img is None:
                print(f"Warning: Could not read image {fname}, skipping.")
                continue

            # 2. Pass the loaded 'img' array to the refactored function.
            #    (Assumes you've updated detect_vertical_separators to accept an array)
            separators = detect_vertical_separators(img)

            print(f"{fname}: ({[s['x_mid'] for s in separators]})")

            # 3. Now 'img' is defined and can be used for drawing the debug image.
            if args.debug_dir:
                # Use the 'img' variable that's already in memory
                debug_img = draw_debug(img.copy(), separators)
                cv2.imwrite(os.path.join(args.debug_dir, fname), debug_img)
