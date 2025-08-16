# edupage/normalize.py
import json
from typing import Dict, Any
from .schemas import EDU_PAGE_SCHEMA, sanitize_schema
from .atoms import to_atoms
from .utils.io import dump_json, dump_text
from google import genai
from google.genai import types
from .llm_pool import GeminiKeyPool


PROMPT = """
You are given OCR atoms from a textbook page: columns of line texts in reading order.
Normalize them into EduPageJSON v2 per the response schema.

Populate:
- meta.book_id: bottom or footer label (e.g., "BOOK 1").
- meta.unit_label: merge split unit tokens near the top (e.g., "UN"+"IT"+"1" → "UNIT 1").
- meta.page_number: printed page number.

Sections:
- Identify major headers as sections (e.g., "STRAIGHT TO THE POINT", "EASY TO UNDERSTAND").
- subtitle: a smaller heading immediately under a title, otherwise "".
- Each section uses one region of type "grid" with `columns` = number of content columns.

Rowing rules (critical):
- **Do NOT pair content across columns into the same row.** A row represents content from **one column only**.
  If the page has two columns, emit **two separate rows** (each with a single cell) instead of one row with two cells.
- If a sentence shows a **standalone underline below it** (a blank line visually on the next line), represent that underline as a **separate following row** with one cell and one span:
  [{"kind":"blank","text":"BLANK_LINE"}].
- Only use an inline blank (text + blank + optional trailing text **in the same cell**) when the blank is **inside the sentence line** itself (e.g., “I ____ tea.”).
  Do **not** put a standalone underline into the same row as its prompt text.

Footer:
- Fill logo_text if present (e.g., "KNN"), slogan if present, book_info (e.g., "BOOK 1") and page_no.

Structure rules:
- A cell has at least one span; never output empty arrays.
- Rows do not have to be rectangular; omit cells for columns that have no content for that row.
- Only output {"kind":"blank","text":"BLANK_LINE"} when the page shows a blank.

Critical:
* Use atoms.title_candidates to choose titles/subtitles; prefer exact matches.
* Never drop a section title; if body exists but title is uncertain, choose the nearest candidate.
* If atoms.row_hint is present and the content is a numbered worksheet, create EXACTLY atoms.row_hint rows of
  [{"kind":"text","text":"<n>."},{"kind":"blank","text":"BLANK_LINE"}] and no extra rows.

Good vs Bad examples:

GOOD (separate rows per column)
  "rows": [
    {"cells":[{"spans":[{"kind":"text","text":"Q left col"}]}]},
    {"cells":[{"spans":[{"kind":"text","text":"Q right col"}]}]}
  ]

BAD (paired across columns)  ← avoid
  "rows": [
    {"cells":[
      {"spans":[{"kind":"text","text":"Q left col"}]},
      {"spans":[{"kind":"text","text":"Q right col"}]}
    ]}
  ]

GOOD (standalone underline on next row)
  {"cells":[{"spans":[{"kind":"text","text":"What do you sell?"}]}]},
  {"cells":[{"spans":[{"kind":"blank","text":"BLANK_LINE"}]}]}

BAD (putting standalone underline in same row)  ← avoid
  {"cells":[{"spans":[{"kind":"text","text":"What do you sell?"},{"kind":"blank","text":"BLANK_LINE"}]}]}

Return ONLY JSON matching the response schema.
"""


def _as_pool(api_key_or_pool) -> GeminiKeyPool:
    if isinstance(api_key_or_pool, GeminiKeyPool):
        return api_key_or_pool
    if isinstance(api_key_or_pool, str) and api_key_or_pool.strip():
        return GeminiKeyPool([api_key_or_pool], per_key_cooldown=0, cycle_pause_secs=0)
    raise ValueError("No API key or GeminiKeyPool provided")


def _is_inline_fill(spans: list[dict]) -> bool:
    """True when the blank is inside the sentence (text + blank [+ trailing text])."""
    kinds = [s.get("kind") for s in spans or []]
    # allow TEXT+BLANK or TEXT+BLANK+TEXT as inline
    return kinds in (["text", "blank"], ["text", "blank", "text"])


def enforce_single_column_rows(doc: dict, strict: bool = True) -> dict:
    """
    1) Never pair content across columns: split any row with >1 cell into separate 1-cell rows (if strict).
    2) If a cell is 'text + standalone underline' (TEXT+BLANK only), split into two rows:
       - one row with that TEXT
       - a following row with a single BLANK cell
       Keep TEXT+BLANK+TEXT intact (inline fill).
    """
    for sec in doc.get("sections", []) or []:
        for reg in sec.get("regions", []) or []:
            if reg.get("type") != "grid":
                continue
            new_rows = []
            for row in reg.get("rows", []) or []:
                cells = row.get("cells") or []

                # Step A: split text+standalone underline inside a cell
                processed_cells: list[dict] = []
                extra_rows_after: list[dict] = []
                for cell in cells:
                    spans = cell.get("spans") or []
                    if (
                        len(spans) == 2
                        and _is_inline_fill(spans)
                        and spans[1].get("kind") == "blank"
                    ):
                        # TEXT + BLANK only -> split into two rows
                        processed_cells.append({"spans": [spans[0]]})
                        extra_rows_after.append({"cells": [{"spans": [spans[1]]}]})
                    else:
                        processed_cells.append(cell)

                # Step B: if strict or >1 cell, explode to 1-cell rows
                if strict or len(processed_cells) > 1:
                    for c in processed_cells:
                        new_rows.append({"cells": [c]})
                else:
                    new_rows.append({"cells": processed_cells})

                # Step C: append the extra blank-only rows created by step A
                new_rows.extend(extra_rows_after)

            reg["rows"] = new_rows
    return doc


def strip_empty_cells_and_rows(doc: dict) -> dict:
    """Drop empty spans, empty cells, and empty rows; also remove any row-level 'meta'."""
    for sec in doc.get("sections", []) or []:
        for reg in sec.get("regions", []) or []:
            if reg.get("type") != "grid":
                continue
            new_rows = []
            for row in reg.get("rows", []) or []:
                new_cells = []
                for cell in row.get("cells", []) or []:
                    spans = [
                        s
                        for s in (cell.get("spans") or [])
                        if (s.get("kind") != "text" or (s.get("text") or "").strip())
                    ]
                    if spans:
                        new_cells.append({"spans": spans})
                if new_cells:
                    new_rows.append({"cells": new_cells})  # no 'meta'
            reg["rows"] = new_rows
    return doc


def normalize_with_gemini(
    image_path: str, api_key_or_pool, debug_dir, log
) -> Dict[str, Any]:
    pool = _as_pool(api_key_or_pool)

    atoms = to_atoms(image_path, api_key_or_pool, debug_dir, log)
    atoms_text = json.dumps(atoms, ensure_ascii=False)

    schema_safe = sanitize_schema(EDU_PAGE_SCHEMA)
    cfg = types.GenerateContentConfig(
        response_mime_type="application/json",
        response_schema=schema_safe,
        temperature=0.0,
        top_p=0.1,
        top_k=1,
        candidate_count=1,
    )

    with open(image_path, "rb") as f:
        image_bytes = f.read()

    dump_text(debug_dir, "prompt.txt", PROMPT)
    dump_text(debug_dir, "atoms_sent.json", atoms_text)

    import time

    t0 = time.perf_counter()

    def _call(client: genai.Client):
        return client.models.generate_content(
            model="gemini-2.5-flash",
            contents=[
                types.Part.from_bytes(data=image_bytes, mime_type="image/jpeg"),
                f"Here are OCR atoms (JSON):\n{atoms_text}\n\n{PROMPT}",
            ],
            config=cfg,
        )

    resp = pool.call(_call)
    t_ms = (time.perf_counter() - t0) * 1000
    log.info("gemini: response received in %.1f ms", t_ms)

    raw_text = getattr(resp, "text", None)
    if raw_text:
        dump_text(debug_dir, "gemini_raw.txt", raw_text)

    data = resp.parsed if getattr(resp, "parsed", None) else json.loads(resp.text)
    if not isinstance(data, dict):
        raise ValueError("Gemini did not return a JSON object")
    if "sections" not in data or "meta" not in data or "footer" not in data:
        raise ValueError("Missing required top-level keys in Gemini response")

    dump_json(debug_dir, "05_normalized_raw", data)
    data = strip_empty_cells_and_rows(data)
    data = enforce_single_column_rows(data, strict=True)
    dump_json(debug_dir, "06_normalized_final", data)
    return data
