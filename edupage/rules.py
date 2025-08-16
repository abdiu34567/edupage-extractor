# edupage/rules.py
import cv2
import numpy as np
from typing import List, Tuple


def _expand(box, pad):
    x1, y1, x2, y2 = box
    return (max(0, x1 - pad), max(0, y1 - pad), x2 + pad, y2 + pad)


def _dedupe_rules(
    rules: List[Tuple[int, int, int, int]], y_tol: int = 3
) -> List[Tuple[int, int, int, int]]:
    if not rules:
        return []
    by_y = sorted(rules, key=lambda r: (r[1] + r[3]) // 2)
    bands: List[List[Tuple[int, int, int, int]]] = []
    band: List[Tuple[int, int, int, int]] = [by_y[0]]

    def ymid(r):
        return (r[1] + r[3]) // 2

    for r in by_y[1:]:
        if abs(ymid(r) - ymid(band[-1])) <= y_tol:
            band.append(r)
        else:
            bands.append(band)
            band = [r]
    bands.append(band)

    merged: List[Tuple[int, int, int, int]] = []
    for b in bands:
        x1 = min(r[0] for r in b)
        x2 = max(r[2] for r in b)
        y = int(round(sum(ymid(r) for r in b) / len(b)))
        merged.append((x1, y, x2, y))
    return merged


def detect_long_horizontal_rules(
    image_path: str,
    ocr_lines: list | None,
    log,
    min_len_ratio: float = 0.14,
    max_thickness_ratio: float = 0.012,
    bridge_scales: tuple[float, ...] = (1 / 90, 1 / 60, 1 / 40),
    close_iter: int = 1,
) -> List[Tuple[int, int, int, int]]:
    gray = cv2.imdecode(np.fromfile(image_path, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
    if gray is None:
        log.warning("rules: failed to open %s", image_path)
        return []

    h, w = gray.shape[:2]
    blur = cv2.GaussianBlur(gray, (3, 3), 0)
    _, bw = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    ink = 255 - bw

    if ocr_lines:
        txt_mask = np.zeros_like(ink)
        pad = max(2, w // 400)
        for l in ocr_lines:
            x1, y1, x2, y2 = _expand(l["box"], pad)
            cv2.rectangle(txt_mask, (x1, y1), (x2, y2), 255, -1)
        ink = cv2.bitwise_and(ink, ink, mask=cv2.bitwise_not(txt_mask))

    acc = np.zeros_like(ink)
    for s in bridge_scales:
        k = max(7, int(w * s))
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (k, 1))
        closed = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, kernel, iterations=close_iter)
        acc = cv2.bitwise_or(acc, closed)

    kernel_open = cv2.getStructuringElement(cv2.MORPH_RECT, (max(1, w // 500), 1))
    acc = cv2.morphologyEx(acc, cv2.MORPH_OPEN, kernel_open, iterations=1)

    min_len = int(w * min_len_ratio)
    max_thick = max(3, int(h * max_thickness_ratio))
    segs: List[Tuple[int, int, int, int]] = []
    cnts, _ = cv2.findContours(acc, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for c in cnts:
        x, y, ww, hh = cv2.boundingRect(c)
        if ww >= min_len and hh <= max_thick and (ww / max(1, hh)) > 8.0:
            segs.append((x, y + hh // 2, x + ww, y + hh // 2))

    segs = _dedupe_rules(segs, y_tol=max(3, h // 300))
    log.info("rules: %d long horizontals", len(segs))
    return segs
