import cv2
import numpy as np
import os, argparse
from typing import List, Tuple


def detect_horizontal_lines(
    gray_image: np.ndarray,
    bordered_regions: List[Tuple[int, int, int, int]],
    debug_dir=None,
    min_width_pct=5.0,
):
    # The function now receives an image array, no need to read from disk.
    gray = gray_image.copy()  # Work on a copy to avoid modifying the original
    page_h, page_w = gray.shape

    # Erase the bordered regions by painting them white before detection.
    if bordered_regions:
        for b in bordered_regions:
            x1, y1, x2, y2 = b
            # Use a small buffer to ensure the border is fully covered
            cv2.rectangle(gray, (x1 - 5, y1 - 5), (x2 + 5, y2 + 5), (255, 255, 255), -1)

    # 1. Contrast boost
    clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8))
    enhanced = clahe.apply(gray)

    # 2. Binary threshold (inverse to make lines white)
    _, thresh = cv2.threshold(enhanced, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    # 3. Edge‑based horizontal line detection (works without vertical gaps)
    sobel = cv2.Sobel(enhanced, cv2.CV_64F, dx=0, dy=1, ksize=3)
    edges = cv2.convertScaleAbs(sobel)
    _, bin_edges = cv2.threshold(edges, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

    # close small breaks in the line caused by nearby glyphs
    # 3. Adaptive threshold + morphology to catch faint lines
    adaptive = cv2.adaptiveThreshold(
        enhanced,
        255,
        cv2.ADAPTIVE_THRESH_MEAN_C,
        cv2.THRESH_BINARY_INV,
        blockSize=15,
        C=10,
    )

    horizontal_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (80, 1))
    detect_horizontal = cv2.morphologyEx(
        adaptive, cv2.MORPH_OPEN, horizontal_kernel, iterations=1
    )

    # 4. Merge and find contours with top-zone filter
    merge_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (120, 1))
    merged = cv2.dilate(detect_horizontal, merge_kernel, iterations=1)

    contours, _ = cv2.findContours(merged, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    vis = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    y_coords, line_details = [], []

    def process_segment(x1, x2, y_mid, h):
        w = x2 - x1
        rel_w = w / page_w * 100

        # If the line's width is less than our threshold, ignore it completely.
        if rel_w < min_width_pct:
            return

        if y_mid > page_h * 0.90:
            return
        zone = (
            "top"
            if y_mid < page_h * 0.33
            else "middle" if y_mid < page_h * 0.66 else "bottom"
        )
        if y_mid < page_h * 0.05 and rel_w > 90:
            return
        if zone == "top" and rel_w > 80:
            return

        # draw
        cv2.line(vis, (x1, y_mid), (x2, y_mid), (0, 0, 255), 2)

        # store metadata
        y_coords.append(y_mid)
        line_details.append(
            {
                "y_mid": y_mid,
                "x_start": x1,
                "x_end": x2,
                "width_px": w,
                "width_pct": round(rel_w, 1),
                "height_px": h,
                "zone": zone,
            }
        )

        # print(
        #     f"[MERGED] y_mid={y_mid}, x_range=({x1},{x2}), "
        #     f"width_px={w}, width_pct={rel_w:.1f}%, h={h}, zone={zone}"
        # )

    # --- Phase 1: bucket contour segments by y_mid ---
    y_buckets = {}
    for c in contours:
        x, y, w, h = cv2.boundingRect(c)

        roi = gray[y : y + h, x : x + w]
        mean_intensity = cv2.mean(roi)[0]
        if mean_intensity > 200:
            continue

        y_mid = y + h // 2
        # put all segments close in vertical position into the same bucket
        found_bucket = None
        for bucket_y in list(y_buckets.keys()):
            if abs(bucket_y - y_mid) <= 2:  # merge tolerance in px
                found_bucket = bucket_y
                break
        if found_bucket is None:
            y_buckets[y_mid] = [(x, x + w, h)]
        else:
            y_buckets[found_bucket].append((x, x + w, h))

    # --- Phase 2: merge x-ranges within each bucket and apply your filters ---
    for bucket_y, segs in y_buckets.items():
        segs.sort()
        merged_x1, merged_x2 = segs[0][0], segs[0][1]
        max_h = segs[0][2]

        for sx1, sx2, sh in segs[1:]:
            if sx1 - merged_x2 <= 5:  # horizontal gap tolerance
                merged_x2 = max(merged_x2, sx2)
                max_h = max(max_h, sh)
            else:
                # process previous merged segment
                process_segment(merged_x1, merged_x2, bucket_y, max_h)
                merged_x1, merged_x2, max_h = sx1, sx2, sh

        # process last merged run in bucket
        process_segment(merged_x1, merged_x2, bucket_y, max_h)

    cv2.line(
        vis,
        (0, int(page_h * 0.95)),
        (page_w, int(page_h * 0.95)),
        (255, 0, 255),
        1,
    )

    zone_priority = {"middle": 0, "top": 1, "bottom": 2}
    line_details.sort(key=lambda d: (zone_priority.get(d["zone"], 99), -d["width_px"]))
    # line_details = line_details[:5]
    y_coords_sorted = sorted({d["y_mid"] for d in line_details})

    # === New: Final overlay export ===
    if debug_dir:
        os.makedirs(debug_dir, exist_ok=True)
        out_path = os.path.join(debug_dir, "final_overlay.png")
        cv2.imwrite(out_path, vis)
        print(f"Saved final overlay -> {out_path}")

    return y_coords_sorted, line_details


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    # parser.add_argument(
    #     "--no-debug", action="store_true", help="Disable debug image saving"
    # )
    parser.add_argument("--dir", required=True)
    parser.add_argument("--ext", default=".jpg")
    parser.add_argument("--debug-dir")
    args = parser.parse_args()

    for fname in os.listdir(args.dir):
        if fname.lower().endswith(args.ext.lower()):
            y_positions = detect_horizontal_lines(
                os.path.join(args.dir, fname),
                debug_dir=(
                    os.path.join(args.debug_dir, os.path.splitext(fname)[0])
                    if args.debug_dir
                    else None
                ),
            )
            print(f"{fname}: {y_positions}")
