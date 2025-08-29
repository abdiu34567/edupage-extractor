# edupage / rules.py
import cv2
import numpy as np
from typing import List, Tuple


def detect_bordered_regions(
    image_path: str, log, min_area_ratio: float = 0.005
) -> List[Tuple[int, int, int, int]]:
    """Detects rectangular bordered regions using Canny edge and contour filtering."""
    gray = cv2.imdecode(np.fromfile(image_path, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
    if gray is None:
        log.warning("bordered_regions: failed to open %s", image_path)
        return []

    h, w = gray.shape[:2]
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blur, 50, 150)

    kernel = np.ones((3, 3), np.uint8)
    dilated_edges = cv2.dilate(edges, kernel, iterations=2)

    contours, _ = cv2.findContours(
        dilated_edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
    )

    regions = []
    min_area = w * h * min_area_ratio
    for cnt in contours:
        x, y, ww, hh = cv2.boundingRect(cnt)
        if ww * hh > min_area and 0.5 < (ww / max(1, hh)) < 15.0:
            contour_area = cv2.contourArea(cnt)
            bbox_area = ww * hh
            if contour_area / bbox_area > 0.85:
                regions.append((x, y, x + ww, y + hh))

    log.info("bordered_regions: detected %d regions", len(regions))
    return regions
