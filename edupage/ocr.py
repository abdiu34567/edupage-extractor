# edupage/ocr.py
import os
import cv2
import numpy as np
from typing import List, Dict, Any
from .utils.io import dump_image


# ---------- light CPU usage knobs ----------
def _cap_threads(n: int):
    n = max(1, int(n))
    for var in (
        "OMP_NUM_THREADS",
        "MKL_NUM_THREADS",
        "OPENBLAS_NUM_THREADS",
        "NUMEXPR_NUM_THREADS",
    ):
        os.environ.setdefault(var, str(n))
    try:
        cv2.setNumThreads(n)
    except Exception:
        pass


_cap_threads(int(os.getenv("CPU_THREADS", "2")))  # default: 2 threads


# ---------- OCR singleton ----------
# edupage/ocr.py  (only the _get_ocr() part shown)
_OCR = None


def _get_ocr(log):
    """
    Create PaddleOCR once and reuse it across images.
    NOTE: PaddleOCR 3.x pipelines no longer accept `use_gpu`.
    """
    global _OCR
    if _OCR is not None:
        return _OCR
    try:
        from paddleocr import PaddleOCR
    except Exception as e:
        raise RuntimeError("PaddleOCR is required. pip install 'paddleocr>=2.7'") from e

    # Keep the log for visibility, but don't pass `use_gpu` to PaddleOCR
    want_gpu = os.getenv("USE_GPU", "0") == "1"
    batch = int(os.getenv("OCR_BATCH", "2"))
    if log:
        log.info("Init PaddleOCR (gpu=%s, batch=%d)", want_gpu, batch)

    _OCR = PaddleOCR(
        lang="en",
        text_recognition_batch_size=batch,
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
    )
    return _OCR


def _preprocess_for_ocr(
    image_path: str, debug_dir, log, scale: float = None, max_side: int = None
):
    """
    Upscale + CLAHE to help small text, but keep defaults conservative for CPU.
    You can override with OCR_SCALE and OCR_MAX_SIDE in .env.
    """
    if scale is None:
        scale = float(os.getenv("OCR_SCALE", "1.3"))  # was 1.7; lower = cooler
    if max_side is None:
        max_side = int(os.getenv("OCR_MAX_SIDE", "2600"))  # was 3900; lower = cooler

    img = cv2.imdecode(np.fromfile(image_path, dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        log.warning("ocr-pre: failed to read image")
        return None

    h, w = img.shape[:2]
    if scale and scale != 1.0:
        img = cv2.resize(
            img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_CUBIC
        )

    h, w = img.shape[:2]
    s = max(h, w)
    if s > max_side:
        r = max_side / float(s)
        img = cv2.resize(img, (int(w * r), int(h * r)), interpolation=cv2.INTER_AREA)

    lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
    L, A, B = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    L2 = clahe.apply(L)
    lab2 = cv2.merge([L2, A, B])
    out = cv2.cvtColor(lab2, cv2.COLOR_LAB2BGR)

    dump_image(debug_dir, "01a_preproc.png", out)
    return out


def run_paddle_ocr(image_path: str, debug_dir, log) -> List[Dict[str, Any]]:
    pre = _preprocess_for_ocr(image_path, debug_dir, log)
    if pre is None:
        return []

    ocr = _get_ocr(log)
    results = ocr.predict(pre) or []
    out: List[Dict[str, Any]] = []
    for res in results:
        j = res.json
        texts = j.get("rec_texts", [])
        scores = j.get("rec_scores", [])
        boxes = j.get("rec_boxes", j.get("rec_polys", []))
        if hasattr(boxes, "tolist"):
            boxes = boxes.tolist()

        for txt, box, sc in zip(texts, boxes, scores):
            if (
                isinstance(box, (list, tuple))
                and len(box) == 4
                and all(isinstance(v, (int, float)) for v in box)
            ):
                x1, y1, x2, y2 = box
            else:
                xs = [p[0] for p in box]
                ys = [p[1] for p in box]
                x1, y1, x2, y2 = min(xs), min(ys), max(xs), max(ys)
            out.append(
                {
                    "text": (txt or "").strip(),
                    "box": [int(x1), int(y1), int(x2), int(y2)],
                    "conf": float(sc or 0),
                }
            )

    log.info("ocr: %d lines", len(out))
    return out
