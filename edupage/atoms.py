# edupage/atoms.py
import os, re, json
from typing import List, Dict, Any, Optional

from .ocr import run_paddle_ocr
from .columns import cluster_columns
from .utils.io import dump_json
from .schemas import HEADER_ONLY_SCHEMA, sanitize_schema

from google import genai
from google.genai import types
from .llm_pool import GeminiKeyPool

_num_re = re.compile(r"^\s*(\d+)[\.\)]\s*$")


def _as_pool(api_key_or_pool) -> GeminiKeyPool:
    """Accept either a string API key or a GeminiKeyPool; return a pool."""
    if isinstance(api_key_or_pool, GeminiKeyPool):
        return api_key_or_pool
    if isinstance(api_key_or_pool, str) and api_key_or_pool.strip():
        # single-key pool (no long sleeps)
        return GeminiKeyPool([api_key_or_pool], per_key_cooldown=0, cycle_pause_secs=0)
    raise ValueError("No API key or GeminiKeyPool provided")


def _extract_numbered_list_hint(lines: List[Dict[str, Any]]) -> Optional[int]:
    nums = sorted(
        {
            int(m.group(1))
            for l in lines
            for m in [_num_re.match(l.get("text", ""))]
            if m
        }
    )
    if not nums or 1 not in nums:
        return None
    n = 1
    while (n + 1) in nums:
        n += 1
    return n if 3 <= n <= 20 else None


def _header_fallback_with_gemini(image_path: str, api_key_or_pool, log) -> dict:
    """
    Ask the model ONLY for big headings + meta hints when OCR is sparse.
    Accepts either a pool or a single API key (str).
    """
    pool = _as_pool(api_key_or_pool)

    with open(image_path, "rb") as f:
        img_bytes = f.read()

    schema_safe = sanitize_schema(HEADER_ONLY_SCHEMA)
    cfg = types.GenerateContentConfig(
        response_mime_type="application/json",
        response_schema=schema_safe,
        temperature=0.0,
        top_p=0.1,
        top_k=1,
        candidate_count=1,
    )

    def _call(client: genai.Client):
        return client.models.generate_content(
            model="gemini-2.5-flash",
            contents=[
                types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"),
                (
                    "Return JSON with:\n"
                    "- 'headings': large printed section/page titles in order (top to bottom),\n"
                    "- and, if visible, 'book_id', 'unit_label', 'page_number'.\n"
                    "Do NOT include body text."
                ),
            ],
            config=cfg,
        )

    resp = pool.call(_call)
    return (
        resp.parsed if getattr(resp, "parsed", None) else json.loads(resp.text or "{}")
    )


def to_atoms(image_path: str, api_key_or_pool, debug_dir, log):
    log.info("atoms: start")
    import time

    t0 = time.perf_counter()

    # 1) OCR lines
    lines = run_paddle_ocr(image_path, debug_dir, log)
    for l in lines:
        l["text"] = re.sub(r"\s+", " ", l.get("text", "")).strip()
    dump_json(debug_dir, "01_ocr_lines", lines)

    # 2) Columns
    cols = cluster_columns(lines, image_path, debug_dir, log, max_cols=3)

    # 3) Title candidates from OCR
    def is_upperish(s: str) -> bool:
        letters = [c for c in s if c.isalpha()]
        return bool(letters) and (
            sum(c.isupper() for c in letters) / len(letters) >= 0.6
        )

    HEADWORDS = {
        "STRAIGHT TO THE POINT",
        "EASY TO UNDERSTAND",
        "WORD BANK",
        "GRAMMAR",
        "VOCABULARY",
        "EXERCISES",
        "PRACTICE",
        "LISTENING",
        "LISTENING COMPREHENSION",
        "ASKING QUESTIONS",
        "READING",
        "WRITING",
        "SPEAKING",
        "LOVE THE JOURNEY.",
    }

    top_y = min((l["box"][1] for l in lines), default=0)
    y_band = top_y + 600
    candidates, seen = [], set()
    for l in lines:
        t = (l["text"] or "").strip()
        if len(t) < 3:
            continue
        y1 = l["box"][1]
        if (y1 <= y_band and is_upperish(t)) or (t.upper() in HEADWORDS):
            U = t.upper()
            if U not in seen:
                candidates.append(t)
                seen.add(U)

    # 4) Sparse OCR? Ask model just for headings/meta
    meta_hints: Dict[str, str] = {}
    if (not cols) or (sum(len(c) for c in cols) < 5):
        try:
            hdr = _header_fallback_with_gemini(image_path, api_key_or_pool, log)
            for t in hdr.get("headings", []) or []:
                tt = (t or "").strip()
                if tt and tt.upper() not in seen:
                    candidates.append(tt)
                    seen.add(tt.upper())
            for k in ("book_id", "unit_label", "page_number"):
                v = (hdr.get(k) or "").strip()
                if v:
                    meta_hints[k] = v
            dump_json(
                debug_dir,
                "03_header_fallback_used",
                {"candidates": candidates, "meta_hints": meta_hints},
            )
        except Exception as e:
            log.warning("header fallback failed: %s", e)

    # 5) Row hint (no rules-based inference anymore)
    def _has_title(cands: list[str], *need: str) -> bool:
        up = " ".join(cands).upper()
        return all(s.upper() in up for s in need)

    row_hint = _extract_numbered_list_hint(lines)
    if _has_title(candidates, "LISTENING", "COMPREHENSION"):
        row_hint = 8

    # 6) Assemble atoms (NO 'rules' key)
    atoms = {
        "image_name": os.path.basename(image_path),
        "columns": [
            [{"text": ln["text"], "box": ln["box"], "conf": ln["conf"]} for ln in col]
            for col in cols
        ],
        "title_candidates": candidates,
        "meta_hints": meta_hints,
        "row_hint": row_hint,
    }

    dur = (time.perf_counter() - t0) * 1000
    log.info(
        "atoms: %d columns | %d total lines | %d title candidates | row_hint=%s (%.1f ms)",
        len(cols),
        sum(len(c) for c in cols),
        len(candidates),
        row_hint,
        dur,
    )
    dump_json(debug_dir, "04_atoms", atoms)
    return atoms
