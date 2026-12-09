"use strict";
// Shows unire-report*.json (made by `unire-report`, see ../bin/unire-report): test results
// and coverage. It runs in a sandboxed frame with no network (docs/addon-viewers.md in
// Unire) and talks to the page only by postMessage: it says "ready", gets "theme" and
// "file" messages, and may send back "reference" (text for the message box) or "problem".
// Everything from the report is drawn as text, never as markup.

const PROTOCOL = 1;
const root = document.getElementById("root");
let report = null, previous = null;
const ui = { filter: "all", find: "", showAll: false };

const send = (msg) => parent.postMessage(Object.assign({ unire: PROTOCOL }, msg), "*");

function h(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") e.className = v;
    else if (k === "style") e.setAttribute("style", v);
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) if (kid != null && kid !== false) e.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  return e;
}

const pct = (d) => (d && d.total ? (100 * d.covered) / d.total : null);
const fmtPct = (p) => (p == null ? "n/a" : p.toFixed(p >= 99.95 || p < 0.05 ? 0 : 1) + "%");
const fmtTime = (s) => (s >= 100 ? Math.round(s) + " s" : s >= 1 ? s.toFixed(1) + " s" : Math.round(s * 1000) + " ms");
const plural = (n, w) => n + " " + w + (n === 1 ? "" : "s");
const tone = (p) => (p == null ? "var(--skip)" : p >= 80 ? "var(--pass)" : p >= 50 ? "var(--warn)" : "var(--fail)");
const ICON = { passed: "✓", failed: "✗", error: "!", skipped: "–" };
const CLASS = { passed: "pass", failed: "fail", error: "error", skipped: "skipped" };
const key = (c) => c.suite + "\u0000" + c.name;

function refButton(label, quote) {
  return h("button", { class: "ref", type: "button", title: "Put a reference to this in your message",
    onclick: (e) => { e.stopPropagation(); e.preventDefault(); send({ type: "reference", label: label.slice(0, 80), quote: quote.slice(0, 500) }); } }, "reference");
}

// ---- comparing with the version before ----
function compare() {
  if (!previous) return null;
  const was = new Map(((previous.tests || {}).cases || []).map((c) => [key(c), c.status]));
  const now = (report.tests || {}).cases || [];
  const newlyFailing = new Set(), fixed = [];
  for (const c of now) {
    const before = was.get(key(c));
    const bad = c.status === "failed" || c.status === "error";
    if (bad && (before === undefined || before === "passed" || before === "skipped")) newlyFailing.add(key(c));
    if (c.status === "passed" && (before === "failed" || before === "error")) fixed.push(c);
  }
  const dl = pct((report.coverage || {}).lines), pl = pct((previous.coverage || {}).lines);
  return { newlyFailing, fixed, coverage: dl != null && pl != null ? dl - pl : null,
    tests: report.tests && previous.tests ? { total: report.tests.total - previous.tests.total, passed: report.tests.passed - previous.tests.passed, failed: (report.tests.failed + report.tests.error) - (previous.tests.failed + previous.tests.error) } : null };
}

function deltaLine(cmp) {
  if (!cmp) return null;
  const parts = [];
  const sign = (n) => (n > 0 ? "+" : n < 0 ? "−" : "±") + Math.abs(n);
  if (cmp.tests) {
    if (cmp.tests.failed) parts.push(h("b", { class: cmp.tests.failed > 0 ? "down" : "up" }, sign(cmp.tests.failed) + " failing"));
    if (cmp.tests.passed) parts.push(h("b", { class: cmp.tests.passed > 0 ? "up" : "down" }, sign(cmp.tests.passed) + " passing"));
    if (cmp.tests.total && !cmp.tests.passed && !cmp.tests.failed) parts.push(h("b", {}, sign(cmp.tests.total) + " tests"));
  }
  if (cmp.coverage != null && Math.abs(cmp.coverage) >= 0.05) parts.push(h("b", { class: cmp.coverage > 0 ? "up" : "down" }, sign(Number(cmp.coverage.toFixed(1))) + " pts coverage"));
  if (!parts.length) return h("div", { class: "delta" }, "No change since the last run.");
  const out = h("div", { class: "delta" }, "Since the last run: ");
  parts.forEach((p, i) => { if (i) out.append(", "); out.append(p); });
  if (cmp.fixed.length) out.append(" · fixed: " + cmp.fixed.slice(0, 3).map((c) => c.name).join(", ") + (cmp.fixed.length > 3 ? " and " + (cmp.fixed.length - 3) + " more" : ""));
  return out;
}

// ---- tests ----
function testsSection(t, cmp) {
  const bad = t.failed + t.error;
  const head = h("div", { class: "card" },
    h("div", { class: "big " + (bad ? "fail" : "pass") }, bad ? plural(bad, "failing test") : "All tests pass"),
    h("div", { class: "muted" }, plural(t.total, "test") + " in " + fmtTime(t.time) + " — " + t.passed + " passed, " + t.failed + " failed, " + t.error + " errors, " + t.skipped + " skipped"),
    h("div", { class: "stack", role: "img", "aria-label": "test results" },
      ["pass:passed", "fail:failed", "error:error", "skipped:skipped"].map((s) => { const [c, k] = s.split(":"); return t[k] ? h("i", { class: c, style: "width:" + (100 * t[k]) / t.total + "%" }) : null; })),
    deltaLine(cmp));
  const chips = h("div", { class: "chips" }, [["all", "All", t.total], ["bad", "Failing", bad], ["skipped", "Skipped", t.skipped]].map(([id, label, n]) =>
    h("button", { class: "chip", type: "button", "aria-pressed": String(ui.filter === id), onclick: () => { ui.filter = id; render(); } }, label + " " + n)));
  const shown = (t.cases || []).filter((c) => ui.filter === "all" || (ui.filter === "bad" ? c.status === "failed" || c.status === "error" : c.status === "skipped"));
  const bySuite = new Map();
  for (const c of shown) { if (!bySuite.has(c.suite)) bySuite.set(c.suite, []); bySuite.get(c.suite).push(c); }
  const suites = [...bySuite.entries()].sort((a, b) => badCount(b[1]) - badCount(a[1]) || a[0].localeCompare(b[0]));
  const list = suites.map(([name, cases]) => {
    const n = badCount(cases);
    const d = h("details", { class: "suite", open: n > 0 || suites.length === 1 || ui.filter !== "all" },
      h("summary", {}, h("span", { class: "name" }, name || "(no suite)"), h("span", { class: "meta" }, cases.length + " shown" + (n ? " · " + n + " failing" : ""))),
      cases.map((c) => caseRow(c, cmp)));
    return d;
  });
  return [h("h2", {}, "Tests"), head, chips, list.length ? list : h("p", { class: "muted" }, "Nothing to show for this filter."),
    t.passedNotListed ? h("p", { class: "muted" }, t.passedNotListed + " more passing tests are counted but not listed.") : null];
}
const badCount = (cases) => cases.filter((c) => c.status === "failed" || c.status === "error").length;

function caseRow(c, cmp) {
  const isBad = c.status === "failed" || c.status === "error";
  const row = h("div", { class: "row" },
    h("span", { class: "icon " + CLASS[c.status], title: c.status }, ICON[c.status]),
    h("span", { class: "cname" }, c.name),
    cmp && cmp.newlyFailing.has(key(c)) ? h("span", { class: "badge fail" }, "new") : null,
    h("span", { class: "time" }, c.time ? fmtTime(c.time) : ""),
    isBad ? refButton("Test " + c.name + " " + c.status, c.suite + "." + c.name + " " + c.status + ": " + (c.message || "").split("\n")[0]) : null);
  const kids = [row];
  if (isBad) {
    if (c.message) kids.push(h("div", { class: "msg error" }, c.message.split("\n")[0].slice(0, 400)));
    if (c.detail) kids.push(h("details", { open: false }, h("summary", { class: "muted" }, "details"), h("pre", {}, c.detail)));
  } else if (c.status === "skipped" && c.message) kids.push(h("div", { class: "msg muted" }, c.message));
  return h("div", { class: "case" }, kids);
}

// ---- coverage ----
function bar(p) { return h("div", { class: "pbar", role: "img", "aria-label": fmtPct(p) }, h("i", { style: "width:" + (p || 0) + "%;background:" + tone(p) })); }

function coverageSection(c, cmp) {
  const lp = pct(c.lines), bp = pct(c.branches);
  const head = h("div", { class: "card" },
    h("div", { class: "big", style: "color:" + tone(lp) }, fmtPct(lp) + " of lines covered"),
    h("div", { class: "muted" }, c.lines.covered + " of " + c.lines.total + " lines" + (bp != null ? " · branches " + fmtPct(bp) + " (" + c.branches.covered + " of " + c.branches.total + ")" : "")),
    bar(lp),
    cmp && cmp.coverage != null && Math.abs(cmp.coverage) >= 0.05 ? h("div", { class: "delta" }, h("b", { class: cmp.coverage > 0 ? "up" : "down" }, (cmp.coverage > 0 ? "+" : "−") + Math.abs(cmp.coverage).toFixed(1) + " points"), " since the last run") : null);
  const needle = ui.find.trim().toLowerCase();
  let files = (c.files || []).filter((f) => !needle || f.name.toLowerCase().includes(needle));
  const incomplete = files.filter((f) => f.lines.covered < f.lines.total);
  const rows = ui.showAll || needle ? files : incomplete;
  const cap = rows.slice(0, ui.showAll || needle ? 400 : 200);
  const find = h("input", { class: "find", type: "search", placeholder: "Filter files", "aria-label": "Filter files", value: ui.find,
    oninput: (e) => { ui.find = e.target.value; const pos = e.target.selectionStart; render(); const again = root.querySelector("input.find"); if (again) { again.focus(); again.setSelectionRange(pos, pos); } } });
  const table = h("table", {}, h("thead", {}, h("tr", {}, h("th", {}, "File"), h("th", {}, ""), h("th", { class: "n" }, "Lines"), h("th", { class: "n" }, "Covered"))),
    h("tbody", {}, cap.map((f) => {
      const p = pct(f.lines);
      return h("tr", {}, h("td", { class: "file" }, f.name, f.missing ? h("div", { class: "miss" }, "not covered: " + f.missing.slice(0, 160)) : null),
        h("td", { style: "width:90px" }, bar(p)),
        h("td", { class: "n" }, f.lines.covered + "/" + f.lines.total),
        h("td", { class: "n", style: "color:" + tone(p) }, fmtPct(p) + " ", f.missing ? refButton(f.name + " " + fmtPct(p), f.name + " is " + fmtPct(p) + " covered; lines not covered: " + f.missing) : null));
    })));
  const hidden = files.length - incomplete.length;
  return [h("h2", {}, "Coverage", h("small", {}, plural(c.files.length, "file"))), head, find,
    cap.length ? table : h("p", { class: "muted" }, needle ? "No file matches." : "Every file is fully covered."),
    !needle && hidden > 0 ? h("div", { class: "more" }, h("button", { class: "chip", type: "button", onclick: () => { ui.showAll = !ui.showAll; render(); } }, ui.showAll ? "Only files with gaps" : "Show " + plural(hidden, "fully covered file"))) : null,
    rows.length > cap.length ? h("p", { class: "muted" }, "Showing " + cap.length + " of " + rows.length + " files.") : null,
    c.filesNotListed ? h("p", { class: "muted" }, c.filesNotListed + " files with the best coverage are not listed.") : null];
}

// ---- the page ----
function render() {
  if (!report) return;
  const cmp = compare();
  const parts = [];
  const when = report.generated ? new Date(report.generated) : null;
  parts.push(h("div", { class: "muted" }, "From " + plural((report.sources || []).length, "report file") + (when && !isNaN(when) ? " · made " + when.toLocaleString() : ""),
    (report.sources || []).length ? h("div", { class: "miss" }, report.sources.map((s) => s.path).join(", ").slice(0, 300)) : null));
  if (report.tests) parts.push(testsSection(report.tests, cmp));
  if (report.coverage) parts.push(coverageSection(report.coverage, cmp));
  if (!report.tests && !report.coverage) parts.push(h("p", { class: "muted" }, "This report has no test results or coverage."));
  const scroll = document.scrollingElement.scrollTop;
  root.replaceChildren(...parts.flat(Infinity).filter(Boolean));
  document.scrollingElement.scrollTop = scroll;
}

function parse(bytes) {
  if (!bytes) return null;
  const data = JSON.parse(new TextDecoder().decode(bytes));
  if (!data || data.unireReport !== 1) throw new Error("this is not a report made by unire-report");
  return data;
}

window.addEventListener("message", (e) => {
  const m = e.data;
  if (!m || m.unire !== PROTOCOL) return;
  if (m.type === "theme") {
    const c = m.colors || {};
    document.documentElement.setAttribute("data-theme", m.mode === "dark" ? "dark" : "light");
    if (c.text) document.documentElement.style.setProperty("--fg", c.text);
    if (c.background) document.documentElement.style.setProperty("--bg", c.background);
  } else if (m.type === "file") {
    try {
      report = parse(m.bytes);
      try { previous = parse(m.previous); } catch (_) { previous = null; }
      render();
    } catch (err) {
      send({ type: "problem", message: String(err && err.message || err).slice(0, 200) });
    }
  }
});
send({ type: "ready" });
