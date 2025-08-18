// app.js (top)
console.log("EduPage UI build", "2025-08-16b");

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

// Regions we should NOT auto-chunk again (kept in-memory only)
const frozenRegions = new WeakSet();
function freezeRegionByPath(sIdx, rIdx) {
  const reg = currentData?.sections?.[sIdx]?.regions?.[rIdx];
  if (reg) frozenRegions.add(reg);
}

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

function normalizeRowsByChunking(reg) {
  // If user edited this region, do NOT auto-chunk again.
  if (frozenRegions.has(reg)) return Array.isArray(reg.rows) ? reg.rows : [];

  const cols = Math.max(1, parseInt(reg.columns || 1, 10));
  const rows = Array.isArray(reg.rows) ? reg.rows : [];
  if (cols === 1 || rows.length === 0) return rows;

  const alreadyMulti = rows.some(
    (r) => Array.isArray(r.cells) && r.cells.length > 1
  );
  if (alreadyMulti) return rows;

  const flat = [];
  for (const r of rows) {
    const c0 = Array.isArray(r.cells) ? r.cells[0] : null;
    if (c0) flat.push(c0);
  }
  if (!flat.length) return rows;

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

function addBlankInline(sIdx, rIdx, rowIdx, colIdx) {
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

  const cell = ensureCell(row, colIdx);
  if (
    !(
      cell.spans[cell.spans.length - 1] &&
      cell.spans[cell.spans.length - 1].kind === "blank"
    )
  ) {
    cell.spans.push({ kind: "blank", text: "BLANK_LINE" });
  }

  freezeRegionByPath(sIdx, rIdx);
  editor.value = JSON.stringify(currentData, null, 2);
  renderJSON();
  setStatus("inline blank added");
  toast(jsonInfo, "Edited (not yet saved)");
}

function addBlankRowAfter(sIdx, rIdx, rowIdx, colIdx) {
  const sec = ensurePath(currentData, ["sections", sIdx], () => ({
    title: "",
    regions: [],
  }));
  const reg = ensurePath(sec, ["regions", rIdx], () => ({
    type: "grid",
    columns: 1,
    rows: [],
  }));
  if (!Array.isArray(reg.rows)) reg.rows = [];

  const newRow = { cells: [] };
  while (newRow.cells.length < colIdx) newRow.cells.push({ spans: [] });
  newRow.cells[colIdx] = { spans: [{ kind: "blank", text: "BLANK_LINE" }] };

  reg.rows.splice(rowIdx + 1, 0, newRow);

  // freeze so normalizeRowsByChunking won’t reshuffle this
  freezeRegionByPath(sIdx, rIdx);

  editor.value = JSON.stringify(currentData, null, 2);
  renderJSON();
  setStatus("new row blank added");
  toast(jsonInfo, "Edited (not yet saved)");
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

      const rows = normalizeRowsByChunking(reg);
      rows.forEach((row, rowIdx) => {
        const cells = safeArr(row.cells);

        for (let c = 0; c < cols; c++) {
          const cellObj = cells[c];
          const cellEl = el("div", "cell" + (cellObj ? "" : " ghost"));

          // --- DND Handlers ---
          // 1. All cells are potential drop targets
          cellEl.addEventListener("dragover", (e) => {
            e.preventDefault();
            e.dataTransfer.dropEffect = "move";
            cellEl.classList.add("drag-over");
          });
          cellEl.addEventListener("dragleave", () => {
            cellEl.classList.remove("drag-over");
          });
          cellEl.addEventListener("drop", (e) => {
            e.preventDefault();
            cellEl.classList.remove("drag-over");
            try {
              const from = JSON.parse(e.dataTransfer.getData("text/plain"));
              const to = { sIdx, rIdx, rowIdx, colIdx: c };
              moveCell(from, to);
            } catch (err) {
              console.error("Drop failed:", err);
            }
          });

          if (cellObj) {
            // Cell with data (even if empty spans array)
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

            // Add actions common to all existing cells
            actions.append(
              iconBtn("＋", "Add blank inline", () =>
                addBlankInline(sIdx, rIdx, rowIdx, c)
              )
            );
            actions.append(
              iconBtn("↵", "Add blank on a new row", () =>
                addNewLineBlank(sIdx, rIdx, rowIdx, c)
              )
            );

            // Actions/attributes for non-empty cells
            if (!cellIsEmpty(cellObj)) {
              cellEl.draggable = true;
              cellEl.addEventListener("dragstart", (e) => {
                e.dataTransfer.setData(
                  "text/plain",
                  JSON.stringify({ sIdx, rIdx, rowIdx, colIdx: c })
                );
                e.dataTransfer.effectAllowed = "move";
                setTimeout(() => cellEl.classList.add("dragging"), 0);
              });
              cellEl.addEventListener("dragend", () => {
                cellEl.classList.remove("dragging");
              });
              actions.append(
                iconBtn("×", "Delete cell", () =>
                  deleteCellAt(sIdx, rIdx, rowIdx, c)
                )
              );
            }

            cellEl.append(actions);
          } else {
            // Ghost cell
            const actions = el("div", "cell-actions");

            const btnInline = el("button", "icon-btn", "＋");
            btnInline.title = "Insert blank inline";
            btnInline.setAttribute("aria-label", "Insert blank inline");
            btnInline.onclick = () =>
              addBlankInline(sIdx, rIdx, rowIdx, c, { createIfMissing: true });
            actions.append(btnInline);

            const btnNewRow = el("button", "icon-btn", "↵");
            btnNewRow.title = "Insert blank on a new row below";
            btnNewRow.setAttribute(
              "aria-label",
              "Insert blank on a new row below"
            );
            btnNewRow.onclick = () => addNewLineBlank(sIdx, rIdx, rowIdx, c);
            actions.append(btnNewRow);

            cellEl.append(actions);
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

// Icon-only buttons
function iconBtn(txt, title, onclick) {
  const b = document.createElement("button");
  b.className = "btn-icon";
  b.textContent = txt;
  if (title) b.title = title;
  b.onclick = onclick;
  return b;
}

// Does a cell have any content?
function cellIsEmpty(cell) {
  if (!cell || !Array.isArray(cell.spans)) return true;
  return cell.spans.length === 0;
}

// After deletions/moves, remove an empty row entirely
function pruneEmptyRow(reg, rowIdx) {
  const row = reg.rows?.[rowIdx];
  if (!row || !Array.isArray(row.cells)) return;
  const allEmpty =
    row.cells.length === 0 || row.cells.every((c) => cellIsEmpty(c));
  if (allEmpty) reg.rows.splice(rowIdx, 1);
}

// Ensure row has cells up to index without null holes
function ensureCell(row, colIdx) {
  if (!Array.isArray(row.cells)) row.cells = [];
  while (row.cells.length <= colIdx) row.cells.push({ spans: [] });
  if (!row.cells[colIdx]) row.cells[colIdx] = { spans: [] };
  return row.cells[colIdx];
}

function rowHasText(row) {
  const cells = Array.isArray(row?.cells) ? row.cells : [];
  return cells.some((cell) => isTextCell(cell));
}

function ensureCell(row, colIdx) {
  if (!Array.isArray(row.cells)) row.cells = [];
  while (row.cells.length <= colIdx) row.cells.push({ spans: [] });
  if (!row.cells[colIdx]) row.cells[colIdx] = { spans: [] };
  return row.cells[colIdx];
}

function addNewLineBlank(sIdx, rIdx, rowIdx, colIdx) {
  const sec = ensurePath(currentData, ["sections", sIdx], () => ({
    title: "",
    regions: [],
  }));
  const reg = ensurePath(sec, ["regions", rIdx], () => ({
    type: "grid",
    columns: 1,
    rows: [],
  }));
  if (!Array.isArray(reg.rows)) reg.rows = [];

  const cols = Math.max(1, parseInt(reg.columns || 1, 10));
  const newCells = [];
  // Create a full row with `cols` number of cells, all initially empty.
  for (let i = 0; i < cols; i++) {
    newCells.push({ spans: [] });
  }
  // Place the new blank cell in the correct column.
  newCells[colIdx] = { spans: [{ kind: "blank", text: "BLANK_LINE" }] };

  const newRow = { cells: newCells };

  reg.rows.splice(rowIdx + 1, 0, newRow);

  freezeRegionByPath(sIdx, rIdx);
  editor.value = JSON.stringify(currentData, null, 2);
  renderJSON();
  setStatus("new line blank added");
  toast(jsonInfo, "Edited (not yet saved)");
}

function moveCell(from, to) {
  // Don't drop on self
  if (
    from.sIdx === to.sIdx &&
    from.rIdx === to.rIdx &&
    from.rowIdx === to.rowIdx &&
    from.colIdx === to.colIdx
  ) {
    return;
  }
  // For simplicity, only allow moves within the same region
  if (from.sIdx !== to.sIdx || from.rIdx !== to.rIdx) {
    console.warn("Cross-region drag and drop is not supported.");
    return;
  }

  const { sIdx, rIdx } = from;
  const reg = currentData.sections[sIdx].regions[rIdx];

  // Get source cell content
  const sourceRow = reg.rows?.[from.rowIdx];
  const sourceCell = sourceRow?.cells?.[from.colIdx];
  if (!sourceRow || cellIsEmpty(sourceCell)) {
    return; // Nothing to move
  }
  const sourceSpans = sourceCell.spans;

  // Get destination cell (ensure path exists)
  const destRow = ensurePath(reg, ["rows", to.rowIdx], () => ({ cells: [] }));
  const destCell = ensureCell(destRow, to.colIdx);
  const destSpans = destCell.spans; // What was there before

  // Swap: destination becomes source, source becomes destination
  destCell.spans = sourceSpans;
  sourceCell.spans = destSpans;

  // Trim trailing empty cells from rows that were modified (cosmetic)
  while (
    sourceRow.cells.length &&
    cellIsEmpty(sourceRow.cells[sourceRow.cells.length - 1])
  ) {
    sourceRow.cells.pop();
  }
  if (sourceRow !== destRow) {
    while (
      destRow.cells.length &&
      cellIsEmpty(destRow.cells[destRow.cells.length - 1])
    ) {
      destRow.cells.pop();
    }
  }

  // If the original source row is now empty, remove it completely.
  // This needs to be done carefully if source and dest are in the same row.
  pruneEmptyRow(reg, from.rowIdx);

  freezeRegionByPath(sIdx, rIdx);
  editor.value = JSON.stringify(currentData, null, 2);
  renderJSON();
  setStatus("cell moved");
  toast(jsonInfo, "Edited (not yet saved)");
}

function deleteCellAt(sIdx, rIdx, rowIdx, colIdx) {
  const sec = ensurePath(currentData, ["sections", sIdx], () => ({
    title: "",
    regions: [],
  }));
  const reg = ensurePath(sec, ["regions", rIdx], () => ({
    type: "grid",
    columns: 1,
    rows: [],
  }));
  const row = reg.rows?.[rowIdx];
  if (!row) return;

  ensureCell(row, colIdx).spans = [];

  pruneEmptyRow(reg, rowIdx);
  freezeRegionByPath(sIdx, rIdx);
  editor.value = JSON.stringify(currentData, null, 2);
  renderJSON();
  setStatus("cell deleted");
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
