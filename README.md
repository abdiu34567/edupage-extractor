# Edupage Extractor

Extract structured JSON from textbook page scans using OCR (PaddleOCR) + Gemini models.
Supports multi-key Gemini API pools with cooldowns for free-tier accounts.

---

## 🚀 Setup

Clone and install dependencies:

```bash
git clone https://github.com/yourname/edupage-extractor.git
cd edupage-extractor
pip install -r requirements.txt
```

Make sure you have **Python 3.10+**.

---

## 🔑 Environment Variables

Copy `.env.example` → `.env` and set:

```ini
# Either a single key:
GEMINI_API_KEY=your_key_here

# Or multiple keys (comma-separated):
GEMINI_API_KEYS=key1,key2,key3,key4

# Optional overrides
PER_KEY_COOLDOWN=60       # seconds before reusing the same key
CYCLE_PAUSE_SECS=300      # pause after cycling through all keys (default 5 min)
SLEEP_BETWEEN_IMAGES=2    # extra pause between individual images (helps CPU/GPU thermals)
```

---

## 🖼️ Batch Processing

Run against images in `examples/`:

```bash
python -m scripts.run_batch --images "examples/*.jpg" --out runs
```

Options:

- `--images` glob pattern(s) of input images
- `--dir` directory containing `.jpg/.jpeg/.png` files
- `--out` output directory (JSON + debug artifacts)
- `--debug-level` logging verbosity (`DEBUG`, `INFO`, …)
- `--per-key-cooldown` override per-key cooldown (sec)
- `--cycle-pause-secs` override pause after cycling keys
- `--sleep-between` add pause between requests

Example with custom timings:

```bash
python -m scripts.run_batch \
  --images "examples/*.jpg" \
  --out runs \
  --per-key-cooldown 60 \
  --cycle-pause-secs 300 \
  --sleep-between 2
```

---

## ⚙️ How It Works

1. **OCR layer** – PaddleOCR extracts raw text lines.
2. **LLM normalization** – Gemini converts lines + image into structured JSON.
3. **Fallbacks** – When OCR is sparse, `_header_fallback_with_gemini` queries Gemini for headings and metadata.
4. **Key pool** – Multiple API keys rotate in sequence with cooldowns, respecting free-tier rate limits.

---

## 📦 Requirements

See [`requirements.txt`](requirements.txt):

- Core: `numpy`, `opencv-python`, `pillow`
- OCR: `paddleocr`, `paddlepaddle` (or `paddlepaddle-gpu`)
- ML: `scikit-learn`
- LLM: `google-genai`
- API server (optional): `fastapi`, `uvicorn`

---

## ⚠️ Notes & Gotchas

- **Thermals**: On laptops/CPUs without throttling, add `--sleep-between 2` or set `SLEEP_BETWEEN_IMAGES=2` in `.env`.
- **OCR install**: If you hit `ValueError: Unknown argument: use_gpu`, upgrade to `paddleocr>=2.7` and `paddlepaddle>=2.6`.
- **Key pool**: Works with either a single API key or multiple keys.
- **GPU OCR**: Install `paddlepaddle-gpu` matching your CUDA version.
