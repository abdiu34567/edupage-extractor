const $ = (sel) => document.querySelector(sel);
const listEl = $("#list");
const statusEl = $("#status");
const imgEl = $("#pageImg");
const editor = $("#editor");
const zoom = $("#zoom"),
  zoomVal = $("#zoomVal");
const imgInfo = $("#imgInfo"),
  jsonInfo = $("#jsonInfo");
const renderRoot = $("#renderRoot");
const tabRender = $("#tabRender"),
  tabJson = $("#tabJson");
const renderView = $("#renderView"),
  jsonView = $("#jsonView");

let manifest = [];
let currentId = null;
let currentData = null;

function setStatus(msg) {
  statusEl.textContent = msg;
}
function toast(el, msg) {
  el.textContent = msg;
  setTimeout(() => (el.textContent = "—"), 2500);
}

// ---------- data loading ----------
async function loadList() {
  setStatus("loading list…");
  const res = await fetch("/api/list");
  if (!res.ok) {
    setStatus("failed to load list");
    return;
  }
  const data = await res.json();
  manifest = data.items || [];
  listEl.innerHTML = "";
  manifest.forEach((item) => {
    const li = document.createElement("li");
    li.textContent = item.id;
    li.onclick = () => openPage(item.id);
    li.dataset.id = item.id;
    listEl.appendChild(li);
  });
  setStatus(`loaded ${manifest.length} pages`);
  if (manifest.length) openPage(manifest[0].id);
}

function markActive(id) {
  listEl.querySelectorAll("li").forEach((li) => {
    li.classList.toggle("active", li.dataset.id === id);
  });
}

async function openPage(id) {
  setStatus(`loading ${id}…`);
  const res = await fetch(`/api/page/${encodeURIComponent(id)}`);
  if (!res.ok) {
    setStatus("failed to load page");
    return;
  }
  const data = await res.json();
  currentId = id;
  currentData = data.data;
  imgEl.src = data.image;
  editor.value = JSON.stringify(currentData, null, 2);
  markActive(id);
  setStatus(`loaded ${id}`);
  imgInfo.textContent = data.image;
  jsonInfo.textContent = data.json_path;

  // default zoom = 100% (or last remembered zoom)
  const desired = getSavedZoom() ?? 100;
  if (imgEl.complete) {
    setZoom(desired);
  } else {
    imgEl.onload = () => setZoom(desired);
  }

  renderJSON(); // initial render
  // default to Render tab
  activateTab("render");
}

// ---------- zoom ----------
const ZOOM_KEY = "ui.zoom";

function setZoom(pct) {
  const clamped = Math.max(10, Math.min(300, parseInt(pct, 10) || 100));
  zoom.value = String(clamped);
  applyZoom();
  // persist between page loads (optional)
  try {
    localStorage.setItem(ZOOM_KEY, String(clamped));
  } catch {}
}

function getSavedZoom() {
  try {
    const v = parseInt(localStorage.getItem(ZOOM_KEY), 10);
    return Number.isFinite(v) ? v : null;
  } catch {
    return null;
  }
}

function applyZoom() {
  const z = parseInt(zoom.value, 10);
  zoomVal.textContent = z + "%";
  imgEl.style.transform = `scale(${z / 100})`;
}
zoom.addEventListener("input", applyZoom);
function fitWidth() {
  imgEl.style.transform = "scale(1)";
  const wrap = imgEl.parentElement.getBoundingClientRect();
  const doFit = () => {
    const natW = imgEl.naturalWidth || imgEl.width;
    if (natW > 0) {
      const scale = (wrap.width - 20) / natW;
      const pct = Math.max(10, Math.min(300, Math.round(scale * 100)));
      zoom.value = pct;
      applyZoom();
    }
  };
  if (imgEl.complete) doFit();
  else imgEl.onload = doFit;
}
$("#fit").onclick = fitWidth;
$("#reload").onclick = () => currentId && openPage(currentId);

// ---------- tabs ----------
function activateTab(which) {
  const isRender = which === "render";
  tabRender.classList.toggle("active", isRender);
  tabJson.classList.toggle("active", !isRender);
  renderView.classList.toggle("active", isRender);
  jsonView.classList.toggle("active", !isRender);
  if (isRender) {
    // if user edited JSON, try to parse & refresh preview
    try {
      currentData = JSON.parse(editor.value);
      renderJSON();
    } catch (e) {
      /* keep previous currentData, user will fix JSON */
    }
  }
}
tabRender.onclick = () => activateTab("render");
tabJson.onclick = () => activateTab("json");

// ---------- renderer ----------

function isBlankCell(cell) {
  const spans = Array.isArray(cell?.spans) ? cell.spans : [];
  return spans.length > 0 && spans.every((sp) => sp.kind === "blank");
}
function isTextCell(cell) {
  const spans = Array.isArray(cell?.spans) ? cell.spans : [];
  return spans.some((sp) => sp.kind !== "blank");
}

// Reflow 1-cell rows into N columns by chunking in reading order.
// If any row already has >1 cells, we assume the data is already laid out and skip.
// Mutates reg.rows so indices match for +Blank edits later.
function normalizeRowsByChunking(reg) {
  const cols = Math.max(1, parseInt(reg.columns || 1, 10));
  const rows = Array.isArray(reg.rows) ? reg.rows : [];
  if (cols === 1 || rows.length === 0) return rows;

  // If any row already has multiple cells, leave as-is (mixed layouts are respected).
  const alreadyMulti = rows.some(
    (r) => Array.isArray(r.cells) && r.cells.length > 1
  );
  if (alreadyMulti) return rows;

  // Flatten the single-cell rows in order (skip totally empty rows)
  const flat = [];
  for (const r of rows) {
    const c0 = Array.isArray(r.cells) ? r.cells[0] : null;
    if (c0) flat.push(c0);
  }
  if (!flat.length) return rows;

  // Chunk into rows of `cols` cells. Do NOT pad with empty objects;
  // the renderer will display ghost slots for any missing cell.
  const newRows = [];
  for (let i = 0; i < flat.length; i += cols) {
    newRows.push({ cells: flat.slice(i, i + cols) });
  }

  reg.rows = newRows;
  return reg.rows;
}

function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text != null) n.textContent = text;
  return n;
}

function safeArr(x) {
  return Array.isArray(x) ? x : [];
}

function renderJSON() {
  renderRoot.innerHTML = "";
  if (!currentData) return;

  const secList = safeArr(currentData.sections);
  secList.forEach((sec, sIdx) => {
    const card = el("div", "section");
    const hdr = el("div", "section-hd");
    hdr.append(el("div", "section-title", sec.title || "Untitled"));
    if (sec.subtitle) hdr.append(el("div", "section-sub", "— " + sec.subtitle));
    card.append(hdr);

    const regions = safeArr(sec.regions);
    regions.forEach((reg, rIdx) => {
      if (reg.type !== "grid") return;
      const cols = Math.max(1, parseInt(reg.columns || 1, 10));
      const regionEl = el("div", "region");
      regionEl.style.gridTemplateColumns = `repeat(${cols}, 1fr)`;

      // const rows = safeArr(reg.rows);
      // Reflow single-cell rows into N columns (mutates reg.rows so indices line up for editing)
      const rows = normalizeRowsByChunking(reg);
      rows.forEach((row, rowIdx) => {
        // Make sure row.cells is an array; we treat array order as left->right
        const cells = safeArr(row.cells);

        // Render exactly `cols` columns; if a cell is missing, show a ghost slot
        for (let c = 0; c < cols; c++) {
          const cellObj = cells[c];
          const cellEl = el("div", "cell" + (cellObj ? "" : " ghost"));

          if (cellObj) {
            const spans = safeArr(cellObj.spans);
            spans.forEach((sp) => {
              if (sp.kind === "blank") {
                cellEl.append(el("span", "span-blank"));
              } else {
                const t = typeof sp.text === "string" ? sp.text : "";
                cellEl.append(el("span", "span-text", t));
              }
            });
            const actions = el("div", "cell-actions");
            const addBtn = el("button", null, "＋ Blank");
            addBtn.onclick = () => addBlankSpan(sIdx, rIdx, rowIdx, c);
            actions.append(addBtn);
            cellEl.append(actions);
          } else {
            const addGhost = el("button", null, "＋ Blank");
            addGhost.onclick = () =>
              addBlankSpan(sIdx, rIdx, rowIdx, c, {
                createIfMissing: true,
              });
            cellEl.append(addGhost);
          }

          regionEl.append(cellEl);
        }
      });

      card.append(regionEl);
    });

    renderRoot.append(card);
  });
}

function ensurePath(obj, path, maker) {
  // path is array of keys/indexes; create along the way using maker(levelKey) -> new object
  let cur = obj;
  for (let i = 0; i < path.length; i++) {
    const k = path[i];
    if (cur[k] == null) {
      cur[k] = maker ? maker(k) : {};
    }
    cur = cur[k];
  }
  return cur;
}

function addBlankSpan(sIdx, rIdx, rowIdx, colIdx, opts = {}) {
  const sec = ensurePath(currentData, ["sections", sIdx], () => ({
    title: "",
    regions: [],
  }));
  const reg = ensurePath(sec, ["regions", rIdx], () => ({
    type: "grid",
    columns: 1,
    rows: [],
  }));
  const row = ensurePath(reg, ["rows", rowIdx], () => ({ cells: [] }));
  if (!Array.isArray(row.cells)) row.cells = [];

  // ensure we have cells up to colIdx without creating holes that stringify to nulls
  while (row.cells.length < colIdx) row.cells.push({ spans: [] }); // pad with empty cells
  if (!row.cells[colIdx]) row.cells[colIdx] = { spans: [] };

  const cell = row.cells[colIdx];
  if (!Array.isArray(cell.spans)) cell.spans = [];
  cell.spans.push({ kind: "blank", text: "BLANK_LINE" });

  // update editor + preview
  editor.value = JSON.stringify(currentData, null, 2);
  renderJSON();
  setStatus("blank inserted");
  toast(jsonInfo, "Edited (not yet saved)");
}

// ---------- editor helpers ----------
$("#pretty").onclick = () => {
  try {
    editor.value = JSON.stringify(JSON.parse(editor.value), null, 2);
  } catch (e) {
    alert("JSON error: " + e.message);
  }
};
$("#findBlanks").onclick = () => {
  const idx = editor.value.indexOf('"kind": "blank"');
  if (idx >= 0) {
    activateTab("json");
    editor.focus();
    editor.setSelectionRange(idx, idx + 15);
  } else {
    alert('No blanks found (looking for `"kind": "blank"`).');
  }
};

async function save() {
  if (!currentId) return;
  // If current view is JSON, parse latest to currentData
  if (jsonView.classList.contains("active")) {
    try {
      currentData = JSON.parse(editor.value);
    } catch (e) {
      alert("Fix JSON first: " + e.message);
      return;
    }
  } else {
    // we’re on Render; sync renderer state back to editor
    editor.value = JSON.stringify(currentData, null, 2);
  }

  setStatus(`saving ${currentId}…`);
  const res = await fetch(`/api/page/${encodeURIComponent(currentId)}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(currentData),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: "unknown error" }));
    alert("Save failed: " + (err.detail || res.statusText));
    setStatus("save failed");
    return;
  }
  setStatus("saved");
  toast(jsonInfo, "Saved ✓ (backup created)");
}
$("#save").onclick = save;

window.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
    e.preventDefault();
    save();
  }
});

// ---------- boot ----------
loadList();
