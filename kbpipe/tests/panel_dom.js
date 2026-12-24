/* A small DOM and clock for running the panel page under node. boot(html, {stages, routes}) -> helpers. */
"use strict";
const vm = require("vm");
function decode(s) { return s.replace(/&hellip;/g, "…").replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'"); }
class Text { constructor(t) { this.data = t; this.parent = null; this.nodeType = 3; } get textContent() { return this.data; } }
const VOID = new Set(["input", "br", "meta", "link", "img", "use", "path", "circle", "ellipse", "rect", "line", "polyline", "polygon"]);
class El {
  constructor(tag, doc) { this.tagName = tag.toLowerCase(); this.attrs = {}; this.children = []; this.parent = null; this.listeners = {}; this.style = {}; this.doc = doc; this.nodeType = 1; this.scrollTop = 0; this.clientHeight = 100; this.scrollHeight = 100; }
  get className() { return this.attrs["class"] || ""; } set className(v) { this.attrs["class"] = String(v); }
  get id() { return this.attrs.id || ""; } set id(v) { this.attrs.id = String(v); }
  get classList() { const s = this; return { add(c) { const a = s.className.split(/\s+/).filter(Boolean); if (a.indexOf(c) < 0) a.push(c); s.className = a.join(" "); }, remove(c) { s.className = s.className.split(/\s+/).filter(x => x && x !== c).join(" "); }, contains(c) { return s.className.split(/\s+/).indexOf(c) >= 0; }, toggle(c, f) { const h = this.contains(c); const on = f === undefined ? !h : !!f; if (on) this.add(c); else this.remove(c); return on; } }; }
  get dataset() { const s = this; return new Proxy({}, { get(_, k) { return s.attrs["data-" + String(k).replace(/[A-Z]/g, m => "-" + m.toLowerCase())]; }, set(_, k, v) { s.attrs["data-" + String(k)] = String(v); return true; } }); }
  getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; } setAttribute(k, v) { this.attrs[k] = String(v); } removeAttribute(k) { delete this.attrs[k]; } hasAttribute(k) { return k in this.attrs; }
  get hidden() { return "hidden" in this.attrs; } set hidden(v) { if (v) this.attrs.hidden = ""; else delete this.attrs.hidden; }
  get disabled() { return "disabled" in this.attrs; } set disabled(v) { if (v) this.attrs.disabled = ""; else delete this.attrs.disabled; }
  get open() { return "open" in this.attrs; } set open(v) { if (v) this.attrs.open = ""; else delete this.attrs.open; }
  get checked() { return "checked" in this.attrs; } set checked(v) { if (v) { this.attrs.checked = ""; if (this.attrs.name) this.doc.all().forEach(e => { if (e !== this && e.attrs.name === this.attrs.name) delete e.attrs.checked; }); } else delete this.attrs.checked; }
  get value() { return this._value !== undefined ? this._value : (this.attrs.value || ""); } set value(v) { this._value = String(v); }
  get title() { return this.attrs.title || ""; } set title(v) { this.attrs.title = v; }
  get tabIndex() { return +(this.attrs.tabindex || 0); } set tabIndex(v) { this.attrs.tabindex = v; }
  get type() { return this.attrs.type || ""; } set type(v) { this.attrs.type = v; }
  get firstChild() { return this.children[0] || null; } get lastChild() { return this.children[this.children.length - 1] || null; } get childNodes() { return this.children; }
  get textContent() { return this.children.map(c => c.textContent).join(""); }
  set textContent(v) { this.children.forEach(c => c.parent = null); this.children = []; if (v !== "" && v != null) this.appendChild(new Text(String(v))); }
  appendChild(c) { if (c.parent) c.parent.removeChild(c); c.parent = this; this.children.push(c); return c; }
  insertBefore(c, ref) { if (c.parent) c.parent.removeChild(c); c.parent = this; const i = ref ? this.children.indexOf(ref) : -1; if (i < 0) this.children.push(c); else this.children.splice(i, 0, c); return c; }
  removeChild(c) { const i = this.children.indexOf(c); if (i >= 0) this.children.splice(i, 1); c.parent = null; return c; }
  contains(o) { for (let n = o; n; n = n.parent) if (n === this) return true; return false; }
  addEventListener(t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); }
  fire(t, ev) { (this.listeners[t] || []).forEach(f => f(Object.assign({ type: t, currentTarget: this, target: this, key: "", preventDefault() {} }, ev || {}))); }
  focus() { this.doc.activeElement = this; } scrollIntoView() {} showModal() { this.open = true; } close() { this.open = false; }
  getBoundingClientRect() { return { left: 0, top: 0, right: 10, bottom: 10, width: 10, height: 10 }; }
  all() { const out = []; (function walk(n) { n.children.forEach(c => { if (c.nodeType === 1) { out.push(c); walk(c); } }); })(this); return out; }
  querySelectorAll(sel) { const steps = sel.trim().split(/\s+/).map(parseStep); return this.all().filter(e => matchChain(e, steps, this)); }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
}
function parseStep(s) {
  const st = { tag: null, id: null, cls: [], attrs: [], checked: false };
  const re = /^([a-zA-Z][\w-]*)|#([\w-]+)|\.([\w-]+)|\[([\w:-]+)(?:=("[^"]*"|[^\]]*))?\]|:(checked)/y; let m;
  while (re.lastIndex < s.length && (m = re.exec(s))) { if (m[1]) st.tag = m[1].toLowerCase(); else if (m[2]) st.id = m[2]; else if (m[3]) st.cls.push(m[3]); else if (m[4]) st.attrs.push([m[4], m[5] === undefined ? null : m[5].replace(/^"|"$/g, "")]); else if (m[6]) st.checked = true; }
  return st;
}
function matchOne(e, st) {
  if (st.tag && e.tagName !== st.tag) return false; if (st.id && e.id !== st.id) return false;
  const c = e.className.split(/\s+/); if (st.cls.some(x => c.indexOf(x) < 0)) return false;
  if (st.attrs.some(([k, v]) => !(k in e.attrs) || (v !== null && e.attrs[k] !== v))) return false;
  if (st.checked && !e.checked) return false; return true;
}
function matchChain(e, steps, scope) {
  if (!matchOne(e, steps[steps.length - 1])) return false;
  let i = steps.length - 2, n = e.parent;
  while (i >= 0 && n && n !== scope.parent) { if (n.nodeType === 1 && matchOne(n, steps[i])) i--; n = n.parent; }
  return i < 0;
}
function parseHtml(html, doc) {
  const root = new El("html", doc), stack = [root];
  const re = /<!--[\s\S]*?-->|<!DOCTYPE[^>]*>|<(\/?)([a-zA-Z][\w-]*)((?:"[^"]*"|[^>"])*?)(\/?)>|([^<]+)/g; let m;
  while ((m = re.exec(html))) {
    if (m[5] !== undefined) { const top = stack[stack.length - 1]; if (top.tagName !== "style" && top.tagName !== "script" && m[5].trim() !== "") top.appendChild(new Text(decode(m[5]))); continue; }
    if (!m[2]) continue;
    const tag = m[2].toLowerCase();
    if (m[1]) { for (let i = stack.length - 1; i > 0; i--) if (stack[i].tagName === tag) { stack.length = i; break; } continue; }
    const e = new El(tag, doc); const ar = /([\w:-]+)(?:="([^"]*)")?/g; let a;
    while ((a = ar.exec(m[3]))) e.attrs[a[1]] = a[2] === undefined ? "" : decode(a[2]);
    stack[stack.length - 1].appendChild(e);
    if (tag === "script" || tag === "style") { const end = html.indexOf("</" + tag, re.lastIndex); re.lastIndex = html.indexOf(">", end) + 1; continue; }
    if (!m[4] && !VOID.has(tag)) stack.push(e);
  }
  return root;
}
function boot(html, opt) {
  let now = opt.now || 1700000000000, tid = 1, timers = [];
  const doc = { activeElement: null, title: "", all() { return root.all(); }, createElement: t => new El(t, doc), createElementNS: (n, t) => new El(t, doc), createTextNode: t => new Text(t),
    getElementById(id) { return root.all().filter(e => e.id === id)[0] || null; }, querySelector: s => root.querySelector(s), querySelectorAll: s => root.querySelectorAll(s), fonts: null };
  const root = parseHtml(html, doc); doc.documentElement = root;
  const fetches = [], errors = [];
  function setT(fn, ms, every) { const id = tid++; timers.push({ id, at: now + (ms || 0), fn, every: every || 0 }); return id; }
  class FDate extends Date { constructor(...a) { if (a.length === 0) super(now); else super(...a); } static now() { return now; } }
  const g = { document: doc, console, JSON, Math, Date: FDate, Promise, Array, Object, String, Number, isFinite, isNaN, parseInt, encodeURIComponent, RegExp, Proxy, Error,
    setTimeout: (f, ms) => setT(f, ms), setInterval: (f, ms) => setT(f, ms, ms), clearTimeout: id => { timers = timers.filter(t => t.id !== id); }, clearInterval: id => { timers = timers.filter(t => t.id !== id); },
    requestAnimationFrame: f => setT(f, 16), innerWidth: 1440, navigator: {}, location: { hash: "" },
    matchMedia: () => ({ matches: false }), addEventListener() {},
    fetch(path, o) {
      const rec = { path, method: (o && o.method) || "GET", body: o && o.body ? JSON.parse(o.body) : null, t: now };
      fetches.push(rec);
      const r = opt.handler(path, rec);
      return Promise.resolve({ status: r.status, json: () => Promise.resolve(r.body) });
    } };
  g.window = g; vm.createContext(g);
  const scripts = []; root.all().forEach(e => { if (e.tagName === "script") scripts.push(e); });
  const srcs = [...html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map(m => m[1].replace("__TOKEN__", "tok").replace("__STAGES__", JSON.stringify(opt.stages)));
  srcs.forEach(s => { try { vm.runInContext(s, g); } catch (e) { errors.push(String(e && e.stack || e)); } });
  const H = {
    doc, g, fetches, errors, root, $: id => doc.getElementById(id),
    advance(ms) { const target = now + ms; for (;;) { timers.sort((a, b) => a.at - b.at); const t = timers[0]; if (!t || t.at > target) break; now = t.at; if (t.every) t.at += t.every; else timers.shift(); try { t.fn(); } catch (e) { errors.push(String(e && e.stack || e)); } } now = target; },
    async flush() { for (let i = 0; i < 8; i++) await new Promise(r => setImmediate(r)); },
    async settle(ms) { await H.flush(); H.advance(ms || 0); await H.flush(); },
    click(el) { el.fire("click"); },
    text(el) { function w(n) { if (n.nodeType === 3) return n.data; if (n.hidden || n.tagName === "script" || n.tagName === "style" || n.tagName === "symbol" || n.attrs["aria-hidden"] === "true" && false) return ""; return n.children.map(w).join(" "); } return w(el).replace(/\s+/g, " ").trim(); },
    visible(el) { function w(n) { if (n.nodeType === 3) return n.data; if (n.hidden || ["script", "style", "svg", "dialog"].indexOf(n.tagName) >= 0 && n.tagName !== "svg" || n.tagName === "svg") return ""; if (n.tagName === "dialog" ) return ""; return n.children.map(w).join(" "); } return w(el).replace(/\s+/g, " ").trim(); },
    tiles() { const o = {}; doc.getElementById("cols").querySelectorAll("button").forEach(b => { o[b.attrs["data-n"]] = { cls: b.className, aria: b.attrs["aria-label"], pressed: b.attrs["aria-pressed"] }; }); return o; },
  };
  return H;
}
module.exports = { boot };

/* ---------------- scenarios: node panel_dom.js <scenario> <fixtures.json>  ->  one JSON line of observations ---------------- */
if (require.main === module) {
  const fs = require("fs");
  const F = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
  const html = F.html;
  const posts = [];
  function handler(extra) {
    return (path, rec) => {
      const u = path.split("?")[0];
      if (rec.method === "POST") { const r = extra && extra(path, rec); return r || { status: 200, body: { ok: true, label: "new_run" } }; }
      if (u === "/api/progress") { const lb = decodeURIComponent((path.split("label=")[1] || "").split("&")[0]); const p = F.progress[lb || F.current]; return p ? { status: 200, body: p } : { status: 404, body: { error: "no such update" } }; }
      if (u === "/api/status") return { status: 200, body: F.status };
      if (u === "/api/history") return { status: 200, body: F.history };
      if (u === "/api/overview") return { status: 200, body: F.overview };
      return { status: 404, body: {} };
    };
  }
  const mk = (cur, extra, st) => { F.current = cur; if (st) F.status = st; return boot(html, { stages: F.stages, handler: handler(extra), now: 1796000000000 }); };
  const sc = process.argv[2];
  (async () => {
    const out = { errors: [] };
    if (sc === "sheet") {
      let n = 0;
      const H = mk(F.idle, (p, rec) => { if (p === "/api/start") { n++; return n === 1 ? { status: 428, body: { db_path: "/x/kb.db", command: "kbpipe update --quick", kb_sha1: "a".repeat(40), may_do: ["Write the KB"] } } : { status: 200, body: { label: "lbl" } }; } });
      await H.settle(50);
      H.click(H.$("newrun")); out.open = H.$("sheet").open;
      const rw = H.doc.querySelector("input[name=preset][value=weekly]"); rw.checked = true; rw.fire("change");
      H.$("o-max").value = "3"; H.$("o-label").value = "mine";
      H.$("o-skip").querySelectorAll("input").forEach(c => { if (c.value === "audit") c.checked = true; });
      H.$("o-nopr").checked = true;
      H.$("go").fire("click"); await H.settle(10);
      out.first = H.fetches.filter(f => f.method === "POST").map(f => f.body);
      out.dlgOpen = H.$("dlg").open; out.dlgCmd = H.text(H.$("dlg-cmd")); out.goText = H.text(H.$("go"));
      H.$("dlg-yes").fire("click"); await H.settle(10);
      out.posts = H.fetches.filter(f => f.method === "POST").map(f => [f.path, f.body]);
      out.sheetClosed = !H.$("sheet").open; out.errors = H.errors;
    } else if (sc === "refused") {
      const H = mk(F.idle, p => p === "/api/start" ? { status: 409, body: { error: "No AI checker is available: X." } } : null);
      await H.settle(50);
      H.click(H.$("newrun")); H.$("go").fire("click"); await H.settle(10);
      out.now = H.text(H.$("why"));
      for (let i = 0; i < 4; i++) { H.advance(2100); await H.flush(); }
      out.later = H.text(H.$("why")); out.open = H.$("sheet").open;
      H.click(H.$("sheet-no")); H.click(H.$("newrun")); out.reopened = H.text(H.$("why")); out.errors = H.errors;
    } else if (sc === "resume" || sc === "stop" || sc === "redo") {
      let n = 0;
      const H = mk(F.current_for[sc], (p, rec) => { if (p !== "/api/stop") { n++; return n === 1 ? { status: 428, body: { db_path: "/x/kb.db", command: "c", kb_sha1: "b".repeat(40), may_do: [] } } : null; } }, F.status_for[sc]);
      await H.settle(50);
      if (sc === "resume") { const b = H.$("ract").children.filter(x => H.text(x) === "Resume")[0]; out.found = !!b; H.click(b); await H.settle(10); H.$("dlg-yes").fire("click"); await H.settle(10); }
      if (sc === "stop") { out.label = H.text(H.$("newrun")); H.click(H.$("newrun")); await H.settle(10); }
      if (sc === "redo") { H.click(H.$("cols").querySelector('[data-n="export"]')); await H.flush(); out.barActs = H.$("ract").children.map(x => H.text(x)); const b = H.$("s-body").querySelectorAll("button").filter(x => H.text(x) === "Redo export")[0]; out.found = !!b; H.click(b); await H.settle(10); H.$("dlg-yes").fire("click"); await H.settle(10); }
      out.posts = H.fetches.filter(f => f.method === "POST").map(f => [f.path, f.body]); out.errors = H.errors;
    } else if (sc === "quit") {
      const H = mk(F.idle); await H.settle(50);
      H.click(H.$("quitbtn")); const a = H.fetches.filter(f => f.method === "POST").length; const t1 = H.text(H.$("quitbtn"));
      H.advance(1000); H.click(H.$("quitbtn")); await H.settle(10);
      out.afterFirst = a; out.firstText = t1; out.posts = H.fetches.filter(f => f.method === "POST").map(f => f.path); out.gone = !H.$("gone").hidden;
      const H2 = mk(F.idle); await H2.settle(50); H2.click(H2.$("quitbtn")); H2.advance(5000); H2.click(H2.$("quitbtn")); out.slowPosts = H2.fetches.filter(f => f.method === "POST").length; out.errors = H.errors.concat(H2.errors);
    } else if (sc === "history") {
      const H = mk(F.idle); await H.settle(50);
      H.click(H.doc.querySelector("#tab-history")); await H.settle(10);
      const rows = H.$("hist").querySelectorAll("tbody tr");
      out.rows = rows.map(r => H.text(r)); out.replayBtns = H.$("hist").querySelectorAll("button").filter(b => /Replay/.test(H.text(b))).length;
      out.sum = H.text(H.$("histsum")); out.errors = H.errors;
    } else if (sc === "survive") {
      const H = mk(F.current_for.survive, null, F.status_for.survive); await H.settle(50);
      H.click(H.$("cols").querySelector('[data-n="audit"]')); await H.flush();
      const body = H.$("s-body"), det = body.querySelectorAll("details")[0];
      det.open = true; det.fire("toggle");
      const link = body.querySelectorAll("summary")[0]; link.focus();
      const tile = H.$("cols").querySelector('[data-n="audit"]'), kids = body.children.slice();
      const before = { active: H.doc.activeElement === link, open: det.open, same: body.children[0] === kids[0], pressed: tile.attrs["aria-pressed"] };
      for (let i = 0; i < 3; i++) { H.advance(2100); await H.flush(); }
      out.unchanged = { before, active: H.doc.activeElement === link, open: det.open, same: body.children.every((c, i) => c === kids[i]) && body.contains(det), pressed: tile.attrs["aria-pressed"], posts: H.fetches.filter(f => f.method === "POST").length, polls: H.fetches.filter(f => f.path.indexOf("/api/progress") === 0).length };
      F.progress[F.current_for.survive].log = F.progress[F.current_for.survive].log.concat(["13:30:00 [verify] 210 of 337 cells checked"]);
      for (let i = 0; i < 3; i++) { H.advance(2100); await H.flush(); }
      out.changedLog = { active: H.doc.activeElement === link, open: det.open, same: body.children.every((c, i) => c === kids[i]) && body.contains(det), logd: H.$("logd").open, logLines: H.$("log").children.length };
      out.errors = H.errors;
    }
    console.log(JSON.stringify(out));
  })();
}
