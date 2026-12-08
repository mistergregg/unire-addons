"use strict";

// The office add-on's viewer for Unire's side panel. Unire runs this page in a
// sandboxed frame with no network and sends it each saved version of a .docx,
// .xlsx or .pptx file the agent is working on (protocol 1, see Unire's
// docs/addon-viewers.md). It draws the file, briefly highlights what changed
// since the version before, and lets the owner click a paragraph, cell or slide
// to mention it in their next message.
//
// Word files are drawn by docx-preview. Excel and PowerPoint files are read here
// with JSZip: a sheet is shown as a table of its values, a slide as its text.

(function () {
  const PROTOCOL = 1;
  const MAX_ROWS = 2000;
  const MAX_COLS = 100;
  const $ = (id) => document.getElementById(id);
  const doc = $("doc");
  const statusBox = $("status");
  const tabs = $("tabs");
  let current = null; // { name, ext }
  let activeSheet = "";
  let rendering = Promise.resolve();

  const send = (msg) => parent.postMessage(Object.assign({ unire: PROTOCOL }, msg), "*");
  const norm = (s) => (s || "").replace(/\s+/g, " ").trim();
  const clip = (s, n) => (s.length > n ? s.slice(0, n - 1) + "…" : s);

  function status(text, problem) {
    statusBox.hidden = !text;
    statusBox.textContent = text || "";
    statusBox.classList.toggle("problem", !!problem);
  }

  function problem(text) {
    status("Couldn't show this file: " + text, true);
    send({ type: "problem", message: text });
  }

  function reference(el, label, quote) {
    el.classList.add("ref");
    el.title = "Click to mention this in your message";
    el.addEventListener("click", (e) => {
      if (window.getSelection && String(window.getSelection()).length) return; // selecting text, not pointing
      e.stopPropagation();
      send({ type: "reference", label, quote: clip(norm(quote), 400) });
    });
  }

  // After a redraw: show the first change, or stay where the owner was.
  function settle(scrollY) {
    const first = doc.querySelector(".changed");
    if (first) first.scrollIntoView({ block: "center" });
    else window.scrollTo(0, scrollY);
  }

  async function xmlOf(zip, path) {
    const f = zip.file(path);
    if (!f) return null;
    const d = new DOMParser().parseFromString(await f.async("string"), "application/xml");
    return d.getElementsByTagName("parsererror").length ? null : d;
  }

  const byLocal = (node, name) => Array.from(node.getElementsByTagNameNS("*", name));
  const textOf = (node, tag) => byLocal(node, tag).map((t) => t.textContent).join("");

  // ---- Word ----

  async function docxParagraphs(buf) {
    if (!buf) return null;
    try {
      const d = await xmlOf(await JSZip.loadAsync(buf), "word/document.xml");
      if (!d) return null;
      const counts = new Map();
      for (const p of byLocal(d, "p")) {
        const t = norm(textOf(p, "t"));
        if (t) counts.set(t, (counts.get(t) || 0) + 1);
      }
      return counts;
    } catch (_) {
      return null;
    }
  }

  async function showDocx(bytes, previous) {
    const before = await docxParagraphs(previous);
    const box = document.createElement("div");
    await docx.renderAsync(bytes, box, null, {
      inWrapper: true, ignoreWidth: false, ignoreHeight: true, breakPages: true,
      ignoreLastRenderedPageBreak: true, experimental: false, useBase64URL: false,
    });
    doc.replaceChildren(box);
    fitPages();
    let n = 0;
    let heading = "";
    for (const p of doc.querySelectorAll("section.docx p")) {
      const t = norm(p.textContent);
      if (!t) continue;
      const isHeading = /heading|title/i.test(p.className);
      if (isHeading) heading = t;
      else n++;
      const label = isHeading ? 'heading "' + clip(t, 50) + '"'
        : "paragraph " + n + (heading ? ' under "' + clip(heading, 40) + '"' : "");
      reference(p, label, t);
      if (before) {
        const left = before.get(t) || 0;
        if (left > 0) before.set(t, left - 1);
        else p.classList.add("changed");
      }
    }
  }

  // Pages are drawn at their real width; scale them to fit the panel.
  function fitPages() {
    const width = doc.clientWidth - 4;
    for (const s of doc.querySelectorAll("section.docx")) {
      s.style.zoom = "";
      const w = s.offsetWidth;
      if (w > width && width > 0) s.style.zoom = String(width / w);
    }
  }
  window.addEventListener("resize", () => { if (current && current.ext === ".docx") fitPages(); });

  // ---- Excel ----

  function colName(n) {
    let s = "";
    for (n++; n > 0; n = Math.floor((n - 1) / 26)) s = String.fromCharCode(65 + ((n - 1) % 26)) + s;
    return s;
  }

  function cellPos(ref) {
    const m = /^([A-Z]+)(\d+)$/.exec(ref || "");
    if (!m) return null;
    let c = 0;
    for (const ch of m[1]) c = c * 26 + ch.charCodeAt(0) - 64;
    return { col: c - 1, row: Number(m[2]) - 1 };
  }

  function showNumber(v) {
    const n = Number(v);
    if (!isFinite(n)) return v;
    return Math.abs(n) >= 1e15 || (n !== 0 && Math.abs(n) < 1e-6) ? String(n) : n.toLocaleString(undefined, { maximumFractionDigits: 6 });
  }

  async function readXlsx(buf) {
    const zip = await JSZip.loadAsync(buf);
    const wb = await xmlOf(zip, "xl/workbook.xml");
    if (!wb) throw new Error("this is not an Excel workbook");
    const rels = await xmlOf(zip, "xl/_rels/workbook.xml.rels");
    const targets = {};
    if (rels) for (const r of byLocal(rels, "Relationship")) targets[r.getAttribute("Id")] = r.getAttribute("Target");
    const sst = await xmlOf(zip, "xl/sharedStrings.xml");
    const shared = sst ? byLocal(sst, "si").map((si) => textOf(si, "t")) : [];
    const sheets = [];
    for (const s of byLocal(wb, "sheet")) {
      const rid = s.getAttribute("r:id") || s.getAttributeNS("http://schemas.openxmlformats.org/officeDocument/2006/relationships", "id");
      let target = targets[rid] || "";
      target = target.startsWith("/") ? target.slice(1) : "xl/" + target.replace(/^\.\//, "");
      const sd = await xmlOf(zip, target);
      const cells = new Map();
      let rows = 0, cols = 0, cut = false;
      if (sd) {
        for (const c of byLocal(sd, "c")) {
          const pos = cellPos(c.getAttribute("r"));
          if (!pos) continue;
          if (pos.row >= MAX_ROWS || pos.col >= MAX_COLS) { cut = true; continue; }
          const t = c.getAttribute("t");
          const v = byLocal(c, "v")[0];
          const f = byLocal(c, "f")[0];
          let text = v ? v.textContent : "";
          let kind = "";
          if (t === "s") text = shared[Number(text)] || "";
          else if (t === "inlineStr") text = textOf(c, "t");
          else if (t === "b") text = text === "1" ? "TRUE" : "FALSE";
          else if (t !== "str" && t !== "e" && text !== "") { text = showNumber(text); kind = "num"; }
          if ((!v || v.textContent === "") && f && f.textContent) { text = "=" + f.textContent; kind = "formula"; }
          if (text === "") continue;
          cells.set(c.getAttribute("r"), { text, kind, formula: f ? f.textContent : "" });
          rows = Math.max(rows, pos.row + 1);
          cols = Math.max(cols, pos.col + 1);
        }
      }
      sheets.push({ name: s.getAttribute("name") || "Sheet", cells, rows, cols, cut });
    }
    return sheets;
  }

  async function showXlsx(bytes, previous) {
    const sheets = await readXlsx(bytes);
    let before = null;
    if (previous) {
      try { before = new Map((await readXlsx(previous)).map((s) => [s.name, s.cells])); } catch (_) {}
    }
    const changedIn = (s) => {
      if (!before) return new Set();
      const old = before.get(s.name) || new Map();
      const out = new Set();
      for (const [ref, c] of s.cells) if (!old.has(ref) || old.get(ref).text !== c.text) out.add(ref);
      for (const ref of old.keys()) if (!s.cells.has(ref)) out.add(ref);
      return out;
    };
    const changes = new Map(sheets.map((s) => [s.name, changedIn(s)]));
    if (!sheets.some((s) => s.name === activeSheet)) activeSheet = "";
    // Follow the agent: show the sheet it just changed.
    const busy = sheets.find((s) => changes.get(s.name).size);
    if (busy && !(changes.get(activeSheet) || new Set()).size) activeSheet = busy.name;
    if (!activeSheet && sheets.length) activeSheet = sheets[0].name;

    tabs.hidden = sheets.length < 2;
    tabs.replaceChildren(...sheets.map((s) => {
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = s.name;
      b.className = (s.name === activeSheet ? "on" : "") + (changes.get(s.name).size ? " has-changes" : "");
      b.addEventListener("click", () => { activeSheet = s.name; drawSheet(s, new Set()); for (const x of tabs.children) x.classList.toggle("on", x === b); });
      return b;
    }));
    const s = sheets.find((x) => x.name === activeSheet);
    if (s) drawSheet(s, changes.get(s.name));
    else doc.replaceChildren(note("This workbook has no sheets."));
  }

  function note(text) {
    const d = document.createElement("div");
    d.className = "note";
    d.textContent = text;
    return d;
  }

  function drawSheet(s, changed) {
    const table = document.createElement("table");
    table.className = "sheet";
    const head = table.insertRow();
    head.appendChild(document.createElement("th"));
    for (let c = 0; c < s.cols; c++) {
      const th = document.createElement("th");
      th.textContent = colName(c);
      head.appendChild(th);
    }
    for (let r = 0; r < s.rows; r++) {
      const tr = table.insertRow();
      const th = document.createElement("th");
      th.className = "row";
      th.textContent = String(r + 1);
      tr.appendChild(th);
      for (let c = 0; c < s.cols; c++) {
        const ref = colName(c) + (r + 1);
        const cell = s.cells.get(ref);
        const td = tr.insertCell();
        if (cell) {
          td.textContent = cell.text;
          if (cell.kind) td.classList.add(cell.kind);
          if (cell.formula) td.title = "=" + cell.formula;
          reference(td, quoteSheet(s.name) + "!" + ref, cell.text);
        }
        if (changed.has(ref)) td.classList.add("changed");
      }
    }
    const wrap = document.createElement("div");
    wrap.className = "sheet-wrap";
    wrap.appendChild(table);
    const parts = [wrap];
    if (!s.rows) parts.unshift(note("This sheet is empty."));
    if (s.cut) parts.push(note("Only the first " + MAX_ROWS + " rows and " + MAX_COLS + " columns are shown."));
    doc.replaceChildren(...parts);
  }

  const quoteSheet = (name) => (/^[A-Za-z0-9_]+$/.test(name) ? name : "'" + name.replace(/'/g, "''") + "'");

  // ---- PowerPoint ----

  async function readPptx(buf) {
    const zip = await JSZip.loadAsync(buf);
    const names = Object.keys(zip.files).filter((n) => /^ppt\/slides\/slide\d+\.xml$/.test(n))
      .sort((a, b) => Number(a.match(/(\d+)\.xml$/)[1]) - Number(b.match(/(\d+)\.xml$/)[1]));
    if (!names.length && !zip.file("ppt/presentation.xml")) throw new Error("this is not a PowerPoint file");
    const slides = [];
    for (const n of names) {
      const d = await xmlOf(zip, n);
      const paras = [];
      if (d) {
        for (const sp of byLocal(d, "sp")) {
          const ph = byLocal(sp, "ph")[0];
          const isTitle = ph && /title/i.test(ph.getAttribute("type") || "");
          for (const p of byLocal(sp, "p")) {
            const t = norm(textOf(p, "t"));
            if (t) paras.push({ text: t, title: isTitle });
          }
        }
      }
      slides.push(paras);
    }
    return slides;
  }

  async function showPptx(bytes, previous) {
    const slides = await readPptx(bytes);
    let before = null;
    if (previous) {
      try { before = (await readPptx(previous)).map((p) => p.map((x) => x.text).join("\n")); } catch (_) {}
    }
    const out = slides.map((paras, i) => {
      const box = document.createElement("div");
      box.className = "slide";
      const h = document.createElement("h3");
      h.textContent = "Slide " + (i + 1);
      box.appendChild(h);
      for (const p of paras) {
        const el = document.createElement("p");
        el.textContent = p.text;
        if (p.title) el.className = "title";
        box.appendChild(el);
      }
      const text = paras.map((x) => x.text).join("\n");
      reference(box, "slide " + (i + 1), text);
      if (before && before[i] !== text) box.classList.add("changed");
      return box;
    });
    doc.replaceChildren(...(out.length ? out : [note("This presentation has no slides yet.")]));
    if (out.length) doc.prepend(note("Slide text only: download the file to see the layout."));
  }

  // ---- messages from Unire ----

  async function show(m) {
    const name = typeof m.name === "string" ? m.name : "";
    const ext = (name.match(/\.[^.]+$/) || [""])[0].toLowerCase();
    if (!(m.bytes instanceof ArrayBuffer)) return problem("no file was sent");
    const previous = m.previous instanceof ArrayBuffer ? m.previous : null;
    const sameFile = current && current.name === name;
    current = { name, ext };
    const scrollY = sameFile ? window.scrollY : 0;
    if (!sameFile) status("Loading " + name + "…");
    try {
      if (ext === ".docx") await showDocx(m.bytes, previous);
      else if (ext === ".xlsx") await showXlsx(m.bytes, previous);
      else if (ext === ".pptx") await showPptx(m.bytes, previous);
      else return problem("this viewer shows .docx, .xlsx and .pptx files");
      if (ext !== ".xlsx") tabs.hidden = true;
      status("");
      settle(scrollY);
    } catch (err) {
      problem(String((err && err.message) || err).slice(0, 200));
    }
  }

  window.addEventListener("message", (e) => {
    if (e.source !== parent) return;
    const m = e.data;
    if (!m || typeof m !== "object" || m.unire !== PROTOCOL) return;
    if (m.type === "theme") {
      document.documentElement.classList.toggle("dark", m.mode === "dark");
    } else if (m.type === "file") {
      rendering = rendering.then(() => show(m)); // one at a time, in order
    }
  });

  send({ type: "ready" });
})();
