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
