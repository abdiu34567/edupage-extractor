# edupage/normalize.py
import json
import copy
from typing import Dict, Any, List
from .schemas import EDU_PAGE_SCHEMA, sanitize_schema
from .atoms import to_atoms
from .utils.io import dump_json, dump_text
from google import genai
from google.genai import types
from .llm_pool import GeminiKeyPool
from .detectors import run_detectors

PROMPT = """
You are an expert document analyzer. Your task is to analyze the given image and create a structured JSON output that strictly follows the provided schema.

## Prime Directive ##
1. Extract **100% of the visible text** on the page — no omissions.
2. Represent the layout faithfully so the JSON can be rendered on a web/app exactly as it appears.

## Ignore Non‑Content Headers ##
- Completely ignore generic form fields at the top of the page such as:
  "Name:", "Date:", "Day:", "Time:", "Teacher:", or any similar label followed by a blank space/line.
- These are not part of the learning material and must not appear in any content blocks.
- Do not include them in `meta`, `title`, or any `sections` output.

## Step 1 — Identify Overall Page Structure ##
- **Meta Data**:
  - **book_id** = The exact series or book title as printed on the page (commonly found in header, footer, or title areas). 
    - Must match the printed title text exactly, including capitalization and numbering.
    - Do **not** infer from headings, task labels, or generic terms (e.g., ignore “Home” from “Homework”).
    - If multiple candidates appear, choose the one representing the overall book/series identity, not a section or exercise name.
  - **unit_label** = The unit/module identifier as printed (e.g., "Unit 01", "Module 2"), matching text exactly.
  - **page_number** = The printed page number in numeric or alphanumeric form.
  - **has_qr_code** = Boolean; `true` if a QR code is visibly present anywhere on the page, else `false`.
- **Avoid Duplication**: Don’t repeat meta text in content blocks.
- **Section Titles**: Most visually prominent text or text above a horizontal line.
- **Headers**: Full-width subheadings unrelated to meta; always their own full row.

## Step 2 — Layout & Row Grouping Rules ##
- Process content **row by row**, top to bottom.
- Each `content_rows` entry represents one horizontal band across the page.
- Each block within that row must include a `column` index:
  - Number columns sequentially from left to right, starting at 0 for the leftmost column.
  - Continue numbering (`column: 0`, `column: 1`, `column: 2`, `column: 3`, …) until all visible columns in the row are captured — there is no maximum column count.
- If multiple blocks appear side by side, place them in the same `content_rows` entry with their respective `column` values.
- If a block spans the full width or has no partner, it still gets its own `content_rows` entry.

## Step 3 — Block Type Rules ##
- **list**:
  - Use when a sequence of items in a section are standalone prompts, questions, or short statements **with no visible answer space, placeholder, or stem**.
  - This includes conversation starters, discussion prompts, or reading-only lists.
  - Combine all items that appear in the same column of a section into a single `list` block’s `items` array.
  - Preserve separate `list` blocks for each column — do NOT merge items from different columns into one block.
  - Merge vertically when possible (multiple visual rows in the same column) to reduce unnecessary block splits.
  - Only create multiple `list` blocks when they are clearly separate, unrelated lists in the layout.
  - Each prompt/question/statement is a string entry in the same `items` array for that block.
  - This classification takes priority over `qa_item` — only use `qa_item` if there is an actual answer space, placeholder, or expected written response.

- **qa_item**:
  - Use for ANY prompt that expects an answer — including:
    • Traditional questions  
    • Slash-style prompts (e.g., "lazy / kid")  
    • Reporter-style exercises  
    • Inline fill-in-the-blank sentences (e.g., "I drink _____ . And you?")  
    • Any line with a visible blank or answer space
  - The `question` must contain ALL visible text and placeholders (underscores, dashes, empty parentheses, etc.) exactly as they appear, along with any trailing text or punctuation (e.g., ". And you?").
  - If the question has printed answer(s) below it, include all visible answers in the `answers` array.
  - If answer lines start with fixed stems like “Yes,” / “No,” / “Maybe,” etc., preserve them exactly, with punctuation, spacing, and placeholders exactly as in the source.
  - If the line in the exercise shows:
      • A label or identifier (e.g., "A)")  
      • Followed by a blank (underscore, empty parenthesis, or space) ending with a question mark ("?")  
    …then that entire label+placeholder is the `question`, and the text above it (the given sentence) goes into `answers`.
    Example:
    ```
    question: "A _____ ?"
    answers: ["Of course you should invite Jess and her friends to your party!"]
    ```
    - If a question has one or more visible blank lines under it, this rule always takes priority — even if there is also a blank, dash, or placeholder inline in the question text.
        • Set `answers` to an array with one entry per visible blank line.
        • Preserve any printed stem text before the blank (e.g., "Yes, ", "No, ").
        • Always represent the blank itself using a placeholder string of underscores `"____"` (matching the style/length in the source), instead of leaving it as an empty string.
        Example:
        Visible lines:
        Yes, _____
        No,  _____
        JSON:
        "answers": ["Yes, ____", "No, ____"]

    - Only if there is a blank, dash, or placeholder **inline** within the `question` text itself **and** there is **no separate printed blank line below**, set `answers` to an empty array `[]`.
    Do NOT repeat the inline placeholder in `answers` — `answers` is used only for physically separate blanks/answer spaces below the question.

- **static_pair**:
  - Use for key-value pairs connected by arrows.
  - Can share a row with other block types.

- **header**:
  - Use for subheadings.
  - Always placed in its own row.

- **paragraph**:
  - Use for standard text blocks.
  - Content goes in `spans`.

- **panel**:
  - Use only for a bordered, shaded, or clearly boxed **content area** that contains multiple related lines or elements grouped together inside the same visible boundary.
  - Do NOT use for small standalone decorative elements, icons, or labels that are simply visually separated or have individual shapes behind them.
  - The key signal is a container that encloses a block of related text or information — not just a background behind one short phrase.
  - Preserve all visible line breaks and the internal layout exactly as they appear using the `rows` array, with each printed line as one string inside its row.
  - Maintain the exact order and grouping of all lines inside the panel so the renderer can reconstruct the boxed section faithfully, regardless of the content type.

- **word_group**:
  - Use for sets of discrete words, short phrases, or even individual characters that are grouped together within each visible row — such as vocabulary banks, character grids, or grouped word/character drills.
  - Preserve the row structure exactly as printed: each visual row in the source becomes one array element, containing all words or characters from that row in the original left‑to‑right order.
  - Do not split rows or merge multiple rows; keep the grouping as it appears on the page so that column/spacing relationships within each row are retained.


- **definition_list**:
  - Use for two-column vocab lists.
  - Include `term`, `term_type`, and `definition`.

- **columnar_pairs**:
  - Use for grid-style key-value pairs.
  - Use `columns` array.

- **choice**:
  - Use for multiple-choice questions.
  - Include `label`, `text`, and `options`.
  - The `text` must preserve any visible placeholder (underscores, blanks, or dashes) exactly as it appears in the source.
  - Do not remove or normalize these placeholders — if the exercise shows “_____” or “—”, include it in the text string in the same position.
  - Preserve all visible punctuation and spacing in the question text and in each option.

## Step 4 — Missing Data ##
- All required keys must be present.
- If a field is visually present but empty (e.g., blank answer line), include an empty string or array.
- Do not omit keys.

## Example Row Alignment ##
```json
{
  "content_rows": [
    {
      "blocks": [
        {
          "type": "qa_item",
          "column": 0,
          "question": "Can you build a new apartment for your grandparents?",
          "answers": ["Yes,____", "No,____"]
        },
        {
          "type": "qa_item",
          "column": 1,
          "question": "Can you cut my hair after your break time?",
          "answers": ["Yes,____", "No,____"]
        }
      ]
    },
    {
      "blocks": [
        {
          "type": "qa_item",
          "column": 0,
          "question": "I drink _____ . And you?",
          "answers": ["____"]
        },
        {
          "type": "qa_item",
          "column": 1,
          "question": "I eat _____ . And you?",
          "answers": ["____"]
        }
      ]
    },
    {
      "blocks": [
        {
          "type": "qa_item",
          "column": 0,
          "question": "To ask _____",
          "answers": []
        },
        {
          "type": "qa_item",
          "column": 1,
          "question": "To flunk _____",
          "answers": []
        },
        {
          "type": "qa_item",
          "column": 2,
          "question": "To play _____",
          "answers": []
        }
      ]
    },
    {
      "blocks": [
        {
          "type": "qa_item",
          "column": 0,
          "question": "A) lazy / kid",
          "answers": ["____"]
        },
        {
          "type": "qa_item",
          "column": 1,
          "question": "B) rude / secretary",
          "answers": ["____"]
        }
      ]
    }
  ]
}

Output only valid JSON matching the schema. Do not include any extra text.
"""


def _as_pool(api_key_or_pool) -> GeminiKeyPool:
    if isinstance(api_key_or_pool, GeminiKeyPool):
        return api_key_or_pool
    if isinstance(api_key_or_pool, str) and api_key_or_pool.strip():
        return GeminiKeyPool([api_key_or_pool], per_key_cooldown=0, cycle_pause_secs=0)
    raise ValueError("No API key or GeminiKeyPool provided")


def cleanup_block(block: dict) -> dict:
    """
    Takes a block from the LLM and returns a clean version with only the
    properties that are valid for its specific type.
    """
    block_type = block.get("type")

    # Define the valid properties for each block type
    valid_props_map = {
        "paragraph": ["type", "column", "spans"],
        "header": ["type", "column", "spans"],
        "word_group": ["type", "column", "rows"],
        "definition_list": ["type", "column", "term", "term_type", "definition"],
        "static_pair": ["type", "column", "pairs"],
        "columnar_pairs": ["type", "columns"],
        "choice": ["type", "label", "column" "text", "options"],
        "image": ["type", "column", "caption"],
        "exercise_item": [
            "type",
            "column",
            "label",
            "prompt_text",
            "has_question_mark",
        ],
        "qa_item": ["type", "column", "question", "answers"],
        "practice_sentence": ["type", "column", "spans"],
        "panel": ["type", "spans", "column", "rows"],
        "list": ["type", "column" "items"],
    }

    valid_props = valid_props_map.get(block_type)

    # If the block type is unknown or has no defined properties, return it as is.
    if not valid_props:
        return block

    # Create a new, clean block with only the valid properties
    clean_block = {}
    for prop in valid_props:
        if prop in block:
            clean_block[prop] = block[prop]

    return clean_block


def normalize_with_gemini(
    image_path: str, api_key_or_pool, debug_dir, log
) -> Dict[str, Any]:
    pool = _as_pool(api_key_or_pool)

    # Get the detected lines to pass as hints
    detected_lines = run_detectors(
        image_path,
        debug_dir,
    )

    atoms = to_atoms(image_path, api_key_or_pool, debug_dir, log)
    atoms["layout_elements"]["detected_horizontal_lines"] = detected_lines[
        "horizontal_lines"
    ]
    atoms["layout_elements"]["detected_vertical_lines"] = detected_lines[
        "vertical_lines"
    ]
    atoms_text = json.dumps(atoms, ensure_ascii=False)

    # Use the FINAL schema for the LLM response
    schema_safe = sanitize_schema(EDU_PAGE_SCHEMA)
    cfg = types.GenerateContentConfig(
        response_mime_type="application/json",
        response_schema=schema_safe,
        temperature=0.0,
        top_k=1,
        max_output_tokens=4000,
        thinking_config=types.ThinkingConfig(thinking_budget=1024),
    )

    with open(image_path, "rb") as f:
        image_bytes = f.read()

    dump_text(debug_dir, "atoms_sent.json", atoms_text)

    import time

    t0 = time.perf_counter()

    def _call(client: genai.Client):
        return client.models.generate_content(
            model="gemini-2.5-flash",
            contents=[
                types.Part.from_bytes(data=image_bytes, mime_type="image/jpeg"),
                f"Here are layout hints (JSON):\n{atoms_text}\n\n{PROMPT}",
            ],
            config=cfg,
        )

    resp = pool.call(_call)
    t_ms = (time.perf_counter() - t0) * 1000
    log.info("gemini: response received in %.1f ms", t_ms)

    # --- NEW: SAFETY CHECK BLOCK ---
    # Check if the response is empty before trying to parse it.
    if not getattr(resp, "text", None):
        log.error("Gemini response was empty, likely due to a safety block.")
        print("--- RAW GEMINI RESPONSE OBJECT ---")
        # The raw response object contains the reason it was blocked.
        print(resp)
        print("---------------------------------")
        raise ValueError(
            "Gemini did not return any content. Check the console for the raw response "
            "object and look for a 'finish_reason' of SAFETY or other errors."
        )
    # --- END SAFETY CHECK BLOCK ---
    try:
        final_data = resp.parsed if getattr(resp, "parsed", None) else json.loads
    except json.JSONDecodeError as e:
        print("JSON parse error:", e)
        print("Raw text from model:\n", resp.text)
        raise

    (resp.text)
    if not isinstance(final_data, dict):
        raise ValueError("Gemini did not return a JSON object")

    # if "sections" in final_data:
    #     for section in final_data["sections"]:
    #         for column in section.get("content_columns", []):
    #             if "blocks" in column:
    #                 # Apply the cleanup function to each block
    #                 clean_blocks = [cleanup_block(b) for b in column["blocks"]]
    #                 column["blocks"] = clean_blocks

    dump_json(debug_dir, "06_normalized_final", final_data)
    return final_data
