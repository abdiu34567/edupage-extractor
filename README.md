## **📄 README Update**

### 🛠 Installation (Development Mode)

Before running any scripts, you need to install this project in **editable mode** so Python can find the `edupage_extractor` package without path hacks.

From the repository root:

```bash
# Install dependencies (if needed)
pip install -r requirements.txt

# Install in editable mode
pip install -e .
```

This will make the `edupage_extractor` package available system-wide in your Python environment while still letting you edit the source code without reinstalling.

---

### 🚀 Running the Extractor

Example usage:

```bash
python -m scripts.run_extractor --image examples/03-023.jpg --out runs --debug-level INFO

python -m scripts.run_batch --images "examples\*.jpg" --out runs --debug-level INFO

# run fast api server
python -m uvicorn server.app:app --reload --port 8000
```

**Arguments:**

- `--image` → Path to the image file you want to process
- `--out` → Output directory
- `--debug-level` → Logging level (`INFO`, `DEBUG`, etc.)

---

### 🔑 Environment Variables

The extractor requires an API key for Gemini.

Create a `.env` file in the project root:

```env
GEMINI_API_KEY=your_api_key_here
```

The extractor will automatically load this `.env` file when running.
