# edupage/columns.py
import numpy as np
from typing import List, Dict, Any
from .utils.io import save_overlay


def cluster_columns(
    lines: List[Dict[str, Any]], image_path: str, debug_dir, log, max_cols: int = 3
):
    import time

    t0 = time.perf_counter()
    if not lines:
        log.info("columns: 0 lines -> 0 columns")
        return []

    xs = np.array(
        [((l["box"][0] + l["box"][2]) / 2.0) for l in lines], dtype=np.float32
    ).reshape(-1, 1)
    best_cols = [lines]
    best_score = -1.0
    best_k = 1
    best_centers = []

    try:
        from sklearn.cluster import KMeans
    except Exception:
        log.warning("sklearn not available; defaulting to 1 column")
        return [sorted(lines, key=lambda L: (L["box"][1], L["box"][0]))]

    for k in range(1, max_cols + 1):
        km = KMeans(n_clusters=k, n_init=10, random_state=0, algorithm="lloyd")
        labels = km.fit_predict(xs)
        cols = [[] for _ in range(k)]
        for l, lab in zip(lines, labels):
            cols[int(lab)].append(l)
        for c in cols:
            c.sort(key=lambda L: (L["box"][1], L["box"][0]))
        centers = sorted(
            [
                float(np.mean([(ln["box"][0] + ln["box"][2]) / 2.0 for ln in c]))
                for c in cols
            ]
        )
        gaps = [centers[i + 1] - centers[i] for i in range(len(centers) - 1)]
        score = min(gaps) if gaps else 1e9
        if score > best_score:
            best_cols, best_score, best_k, best_centers = cols, score, k, centers

    best_cols.sort(
        key=lambda c: (
            np.mean([(ln["box"][0] + ln["box"][2]) / 2.0 for ln in c]) if c else 0.0
        )
    )
    dur = (time.perf_counter() - t0) * 1000
    log.info(
        "columns: chose k=%d (centers=%s, score=%.1f) in %.1f ms",
        best_k,
        [round(c, 1) for c in best_centers],
        best_score,
        dur,
    )

    def _draw(img):
        palette = [(255, 80, 80), (80, 255, 160), (80, 160, 255)]
        for ci, col in enumerate(best_cols):
            color = palette[ci % len(palette)]
            for l in col:
                x1, y1, x2, y2 = l["box"]
                import cv2

                cv2.rectangle(img, (x1, y1), (x2, y2), color, 2)
        return img

    save_overlay(debug_dir, image_path, "03_columns_overlay", _draw)
    return best_cols
