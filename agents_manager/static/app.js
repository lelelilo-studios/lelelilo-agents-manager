"use strict";
// The Agents Manager dashboard. Read-only: it only ever issues GET requests.
// Every string from the server is inserted as text (textContent), never as HTML.
(() => {
  const $ = (id) => document.getElementById(id);
  const SVG_NS = "http://www.w3.org/2000/svg";
  const GB = 2 ** 30, MB = 2 ** 20;
  const APP = "Lelelilo Agents Manager";
  const POLL_MS = 2000;
  const PEEK_MS = 15000;                    // a tab in the background
  const HISTORY_MS = { "1h": 10000, "24h": 60000, "7d": 300000 };
  const ICONS = {
    ok: "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm-1.2 14.4-4.2-4.2 1.5-1.5 2.7 2.7 5.7-5.7 1.5 1.5-7.2 7.2z",
    warn: "M12 2.5 1 21h22L12 2.5zM11 9h2v6h-2V9zm0 8h2v2h-2v-2z",
    crit: "M8.3 2h7.4L22 8.3v7.4L15.7 22H8.3L2 15.7V8.3L8.3 2zM11 7v7h2V7h-2zm0 9v2h2v-2h-2z",
    info: "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm-1 5h2v2h-2V7zm0 4h2v6h-2v-6z",
  };
  const LEVEL_WORD = { ok: "Healthy", warn: "Warning", crit: "Critical", info: "Note" };
  const STATE_WORD = { working: "Working", waiting: "Waiting for you", idle: "Idle", unknown: "Running" };
  const RANK = { ok: 0, info: 0, warn: 1, crit: 2 };

  // Two looks, chosen per device in Settings (look.js has already applied the choice): "glass" is frosted
  // panels over still light; "simple" is the same page made flat, for the least drawing work.
  const root = document.documentElement;
  const glassLook = () => root.dataset.look === "glass";

  // ---------------------------------------------------------------- small helpers

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function setText(e, t) {
    t = t == null ? "" : String(t);
    if (e.textContent !== t) e.textContent = t;
  }
  function setClass(e, c) { if (e.className !== c) e.className = c; }
  function setTitle(e, t) { if (e.title !== t) e.title = t; }
  function setAttr(e, name, value) { if (e.getAttribute(name) !== value) e.setAttribute(name, value); }
  /** A bar's fill. A move worth seeing eases (the transition is in app.css); a small one just lands.
   *  An idle machine jitters by a point or two all day, and easing each of those would keep the page
   *  drawing frames for nothing. */
  function setWidth(e, pct) {
    const v = Math.max(0, Math.min(100, pct || 0));
    const w = v.toFixed(1) + "%";
    if (e.style.width === w) return;
    const eased = e._pct == null || Math.abs(v - e._pct) >= 3;
    const duration = eased ? "" : "0s";
    if (e.style.transitionDuration !== duration) e.style.transitionDuration = duration;
    e._pct = v;
    e.style.width = w;
  }
  function icon(level) {
    const s = document.createElementNS(SVG_NS, "svg");
    s.setAttribute("viewBox", "0 0 24 24");
    s.setAttribute("class", "icon lv-" + level);
    s.setAttribute("aria-hidden", "true");
    const p = document.createElementNS(SVG_NS, "path");
    p.setAttribute("d", ICONS[level] || ICONS.info);
    p.setAttribute("fill", "currentColor");
    s.appendChild(p);
    return s;
  }
  function setIcon(slot, level) {
    if (slot.dataset.level === level) return;
    slot.dataset.level = level;
    slot.replaceChildren(icon(level));
  }
  function chip(level, text) {
    const c = el("span", "chip lv-" + level);
    c.append(icon(level), document.createTextNode(text || LEVEL_WORD[level]));
    return c;
  }
  function bytes(b) {
    if (b == null) return "–";
    const g = b / GB;
    if (g >= 1000) return (g / 1024).toFixed(1).replace(/\.0$/, "") + " TB";
    if (g >= 100) return Math.round(g) + " GB";
    if (g >= 1) return g.toFixed(1).replace(/\.0$/, "") + " GB";
    const m = b / MB;
    return (m >= 10 ? Math.round(m) : m.toFixed(1).replace(/\.0$/, "")) + " MB";
  }
  function signedBytes(b) { return (b < 0 ? "−" : "+") + bytes(Math.abs(b)); }
  function dur(s) {
    s = Math.max(0, Math.round(s));
    if (s < 90) return s + " s";
    if (s < 5400) return Math.round(s / 60) + " min";
    if (s < 36 * 3600) return Math.round(s / 3600) + " h";
    return Math.round(s / 86400) + " days";
  }
  function longDur(s) {
    s = Math.max(0, Math.round(s));
    const plural = (n, w) => n + " " + w + (n === 1 ? "" : "s");
    if (s < 5400) return plural(Math.max(1, Math.round(s / 60)), "minute");
    if (s < 36 * 3600) return plural(Math.round(s / 3600), "hour");
    return plural(Math.round(s / 86400), "day");
  }
  function cores(c) { return (c >= 10 ? c.toFixed(0) : c.toFixed(1)) + (c === 1 ? " core" : " cores"); }
  function rate(bps) {
    if (!bps || bps < 100 * 1024) return "–";
    const m = bps / MB;
    return (m >= 10 ? Math.round(m) : m.toFixed(1)) + " MB/s";
  }
  const pad = (n) => String(n).padStart(2, "0");
  function clock(ts, secs) {
    const d = new Date(ts * 1000);
    return pad(d.getHours()) + ":" + pad(d.getMinutes()) + (secs ? ":" + pad(d.getSeconds()) : "");
  }
  function when(ts) {
    const d = new Date(ts * 1000), n = new Date();
    if (d.toDateString() === n.toDateString()) return "Today " + clock(ts);
    return d.toLocaleDateString(undefined, { month: "short", day: "numeric" }) + ", " + clock(ts);
  }
  const whenIn = (ts) => when(ts).replace(/^Today/, "today");       // inside a sentence

  let settled = false;                      // true once the first snapshot is on screen
  /** Reorder/create/remove children of `parent` so they match `items`, keeping existing nodes. */
  function sync(parent, items, key, make, update) {
    const have = new Map();
    for (const node of parent.children) have.set(node.dataset.key, node);
    let prev = null;
    for (const item of items) {
      const k = String(key(item));
      let node = have.get(k);
      const fresh = !node;
      if (node) have.delete(k); else { node = make(item); node.dataset.key = k; }
      update(node, item);
      if (fresh && settled && "enter" in parent.dataset) {                                  // lists marked data-enter
        if (still()) notice(node, "enter"); else node.classList.add("enter");
      }
      const want = prev ? prev.nextSibling : parent.firstChild;
      if (node !== want) parent.insertBefore(node, want);
      prev = node;
    }
    for (const node of have.values()) node.remove();
  }

  /** Tell a screen reader something once (a quiet line nobody sees). */
  function say(text) {
    const line = $("said");
    line.textContent = "";
    setTimeout(() => { line.textContent = text; }, 50);       // emptied first, so the same words are read again
  }
  function copyText(text, button) {
    const done = () => {                      // the button turns into a green tick for a moment
      say("Copied");
      button._label.textContent = "Copied";
      button.classList.add("copied");
      clearTimeout(button._timer);
      button._timer = setTimeout(() => { button._label.textContent = "Copy"; button.classList.remove("copied"); }, 1500);
    };
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(text).then(done, () => fallbackCopy(text, done));
    } else fallbackCopy(text, done);
  }
  function fallbackCopy(text, done) {      // plain http on the home network has no clipboard API
    const ta = el("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    try { if (document.execCommand("copy")) done(); } catch (e) { /* the command stays selectable */ }
    ta.remove();
  }
  function commandBox(cmd) {
    const box = el("div", "cmd");
    const code = el("code", null, cmd);
    const btn = el("button");
    btn.type = "button";
    btn._label = el("span", null, "Copy");
    btn.append(glyph("copy", "glyph g-copy"), glyph("check", "glyph g-check"), btn._label);
    btn.setAttribute("aria-label", "Copy command");
    btn.addEventListener("click", () => copyText(code.textContent, btn));
    box.append(code, btn);
    box._code = code;
    return box;
  }

  // ---------------------------------------------------------------- sparkline with crosshair

  const tip = $("tip");
  class Spark {
    constructor(label) {
      this.root = el("div", "spark");
      this.root.tabIndex = 0;
      this.root.setAttribute("role", "img");
      this.label = label;
      const svg = document.createElementNS(SVG_NS, "svg");
      svg.setAttribute("viewBox", "0 0 100 100");
      svg.setAttribute("preserveAspectRatio", "none");
      this.area = document.createElementNS(SVG_NS, "path");
      this.area.setAttribute("class", "area");
      this.area.setAttribute("fill", "url(#spark-fill)");
      this.line = document.createElementNS(SVG_NS, "path");
      this.line.setAttribute("class", "line");
      svg.append(this.area, this.line);
      this.hair = el("div", "hair");
      this.dot = el("div", "dot");
      this.now = el("div", "now");          // marks the latest value
      this.none = el("div", "none", "Collecting data…");
      this.hair.hidden = this.dot.hidden = this.now.hidden = true;
      this.root.append(svg, this.now, this.hair, this.dot, this.none);
      this.vals = [];
      this.index = -1;
      this.root.addEventListener("pointermove", (e) => this.hover(e.clientX));
      this.root.addEventListener("pointerdown", (e) => this.hover(e.clientX));
      this.root.addEventListener("pointerleave", () => this.clear());
      this.root.addEventListener("blur", () => this.clear());
      this.root.addEventListener("keydown", (e) => {
        if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
        e.preventDefault();
        const start = this.index < 0 ? this.vals.length - 1 : this.index;
        this.show(this.nearest(start + (e.key === "ArrowLeft" ? -1 : 1), e.key === "ArrowLeft" ? -1 : 1));
      });
    }
    set(vals, t0, step, lo, hi, fmt) {
      Object.assign(this, { vals: vals || [], t0, step, lo, hi, fmt });
      this.draw();
    }
    y(v) { return 100 - 100 * Math.max(0, Math.min(1, (v - this.lo) / ((this.hi - this.lo) || 1))); }
    draw() {
      const v = this.vals, n = v.length;
      let line = "", area = "", open = false, firstX = 0, lastX = 0, gap = 99, any = false;
      for (let i = 0; i < n; i++) {
        if (v[i] == null) { gap++; continue; }
        const x = n > 1 ? (100 * i) / (n - 1) : 0, y = this.y(v[i]);
        if (open && gap > 3) { area += `L${lastX.toFixed(2)},100L${firstX.toFixed(2)},100Z`; open = false; }
        if (!open) { line += `M${x.toFixed(2)},${y.toFixed(2)}`; area += `M${x.toFixed(2)},${y.toFixed(2)}`; firstX = x; open = true; }
        else { const seg = `L${x.toFixed(2)},${y.toFixed(2)}`; line += seg; area += seg; }
        lastX = x; gap = 0; any = true;
      }
      if (open) area += `L${lastX.toFixed(2)},100L${firstX.toFixed(2)},100Z`;
      this.line.setAttribute("d", line);
      this.area.setAttribute("d", area);
      this.none.hidden = any;
      const last = this.nearest(n - 1, -1);
      this.now.hidden = last < 0;
      if (last >= 0) {
        this.now.style.left = (n > 1 ? (100 * last) / (n - 1) : 0) + "%";
        this.now.style.top = this.y(v[last]) + "%";
      }
      this.root.setAttribute("aria-label", this.label + (last >= 0 ? ": now " + this.fmt(v[last]) : ": no data yet")
        + ". Use the arrow keys to read values.");
      if (this.index >= 0) this.show(this.nearest(this.index, -1));
    }
    nearest(i, dir) {
      const v = this.vals;
      i = Math.max(0, Math.min(v.length - 1, i));
      for (let k = 0; k < v.length; k++) {
        const a = i + k * dir, b = i - k * dir;
        if (a >= 0 && a < v.length && v[a] != null) return a;
        if (b >= 0 && b < v.length && v[b] != null) return b;
      }
      return -1;
    }
    hover(clientX) {
      const r = this.root.getBoundingClientRect();
      if (!r.width || !this.vals.length) return;
      this.show(this.nearest(Math.round(((clientX - r.left) / r.width) * (this.vals.length - 1)), 1));
    }
    show(i) {
      if (i < 0) return this.clear();
      this.index = i;
      const n = this.vals.length, x = n > 1 ? (100 * i) / (n - 1) : 0, y = this.y(this.vals[i]);
      this.hair.style.left = this.dot.style.left = x + "%";
      this.dot.style.top = y + "%";
      this.hair.hidden = this.dot.hidden = false;
      const r = this.root.getBoundingClientRect();
      const strong = el("b", null, this.fmt(this.vals[i]));
      const ts = this.t0 + i * this.step;
      tip.replaceChildren(strong, document.createTextNode("  " + (this.step >= 600 ? when(ts) : clock(ts, this.step < 60))));
      tip.hidden = false;
      const px = Math.max(60, Math.min(window.innerWidth - 60, r.left + (r.width * x) / 100));
      tip.style.left = px + "px";
      tip.style.top = Math.max(28, r.top + (r.height * y) / 100 - 10) + "px";
    }
    clear() { this.index = -1; this.hair.hidden = this.dot.hidden = true; tip.hidden = true; }
  }

  // ---------------------------------------------------------------- tips on a touch screen
  // Much is told only by resting the mouse on something (how full a disk is, when the page last heard from the
  // PC, what a mark means). A finger cannot rest: so a tap on such a thing shows its tip for a moment, in the
  // same bubble. Things that already do something when tapped (buttons, links, fields) are left alone.
  let tipTimer = 0, byFinger = false;
  function tipHide() {
    clearTimeout(tipTimer);
    tipTimer = 0;
    tip.hidden = true;
    tip.classList.remove("say", "under");
    removeEventListener("scroll", tipHide, true);
  }
  document.addEventListener("pointerdown", (e) => {
    byFinger = e.pointerType === "touch";
    if (tipTimer) tipHide();
  }, { passive: true });
  document.addEventListener("click", (e) => {
    if (!byFinger || !(e.target instanceof Element)) return;
    const at = e.target.closest("[title]");
    const text = at && at.getAttribute("title");
    if (!text || e.target.closest("a, button, input, select, textarea, summary, label, dialog")) return;
    tip.replaceChildren(document.createTextNode(text));
    tip.classList.add("say");
    tip.hidden = false;
    const r = at.getBoundingClientRect(), half = tip.offsetWidth / 2 + 8;
    tip.style.left = Math.max(half, Math.min(innerWidth - half, r.left + r.width / 2)) + "px";
    const above = r.top - tip.offsetHeight - 12 >= 0;         // no room over it (the header): under it instead
    tip.classList.toggle("under", !above);
    tip.style.top = (above ? r.top - 4 : r.bottom + 4) + "px";
    tipTimer = setTimeout(tipHide, Math.min(7000, 2200 + text.length * 45));
    addEventListener("scroll", tipHide, true);
  });

  // ---------------------------------------------------------------- what this device may do with terminals

  let me = { local: false, watch: 404, type: 404 };
  async function loadMe() {
    try {
      const r = await fetch("/api/me", { cache: "no-store" });
      if (r.ok) {
        me = await r.json();
        $("wiki-btn").hidden = $("m-wiki").hidden = !me.wiki;       // the wiki of saved links and the HQ page: only when set up
        $("hq-btn").hidden = $("m-hq").hidden = !me.hq;
        if (snap) render();
      }
    } catch (e) { /* keep the previous answer */ }
  }

  // ---------------------------------------------------------------- headline tiles

  const TILES = {};
  function makeTile(id, label, withMeter) {
    const root = el("article", "tile glass");
    const top = el("div", "tile-top");
    const chipSlot = el("span");
    const title = el("h2", "tile-label");
    title.append(glyph(id === "mem" ? "memory" : id), document.createTextNode(label));
    top.append(title, chipSlot);
    const value = el("div", "tile-value");
    const num = el("span");
    const unit = el("small");
    value.append(num, unit);
    const spark = new Spark(label + " trend");
    const meaning = el("p", "tile-meaning");
    const meta = el("p", "tile-meta");
    root.append(top, value);
    let meter = null, fill = null;
    if (withMeter) {
      meter = el("div", "meter");
      fill = el("i");
      meter.appendChild(fill);
      root.appendChild(meter);
    }
    root.append(spark.root, meaning, meta);
    $("tiles").appendChild(root);
    TILES[id] = { root, chipSlot, num, unit, spark, meaning, meta, meter, fill, level: null };
  }
  makeTile("cpu", "Processor", true);
  makeTile("mem", "Memory", true);
  makeTile("swap", "Swap", true);
  makeTile("gpu", "Graphics card", true);
  {
    // The graphics card has two limits worth watching: how busy it is, and how full its memory is.
    const t = TILES.gpu;
    t.extra = el("div", "tile-extra");
    t.extraText = el("span");
    t.extraMeter = el("div", "meter");
    t.extraFill = el("i");
    t.extraMeter.appendChild(t.extraFill);
    t.extra.append(t.extraText, t.extraMeter);
    t.root.insertBefore(t.extra, t.meta);
    t.meaning.hidden = true;
  }

  function tileLevel(t, level) {
    if (t.level === level) return;
    t.level = level;
    const raised = level === "warn" || level === "crit";
    t.root.classList.toggle("raised", raised);
    t.chipSlot.replaceChildren(...(raised ? [chip(level)] : []));
    setClass(t.extraMeter || t.meter, "meter" + (raised ? " lv-" + level : ""));
  }
  // Which alerts are about which headline number: they colour its tile here and its small meter in the menu.
  const ALERT_OF = {
    cpu: (a) => a.id === "cpu_wait" || a.id === "temp:cpu" || a.id === "pump",
    mem: (a) => ["mem_low", "mem_pressure", "ram_files", "oom_kill"].includes(a.id),
    swap: (a) => a.id === "swap_high" || a.id === "swap_in",
    gpu: (a) => a.section === "gpu" || a.id === "temp:gpu",
  };
  function worst(alerts, test) {
    let lv = "ok";
    for (const a of alerts) if (test(a) && RANK[a.level] > RANK[lv]) lv = a.level;
    return lv;
  }

  function renderTiles(s) {
    const alerts = s.health.alerts;
    const c = s.cpu, m = s.mem, sw = s.swap, g = s.gpu;

    let t = TILES.cpu;
    setText(t.num, c.busy_pct == null ? "–" : Math.round(c.busy_pct) + "%");
    setText(t.unit, "busy");
    setWidth(t.fill, c.busy_pct);
    const wait = c.wait60_pct || 0;
    setText(t.meaning, wait < 5 ? "No queue: programs get the processor right away."
      : "Programs wait for the processor " + Math.round(wait) + "% of the time.");
    const busyThreads = c.busy_pct == null ? null : (c.busy_pct * c.threads) / 100;
    setText(t.meta, [busyThreads == null ? null : busyThreads.toFixed(1) + " of " + c.threads + " threads in use",
      "load " + c.load1.toFixed(1), c.temp_c == null ? null : Math.round(c.temp_c) + " °C"].filter(Boolean).join(" · "));
    tileLevel(t, worst(alerts, ALERT_OF.cpu));

    t = TILES.mem;
    setText(t.num, bytes(m.used_b));
    setText(t.unit, "of " + bytes(m.total_b) + " in use");
    setWidth(t.fill, (100 * m.used_b) / (m.total_b || 1));
    setText(t.meaning, bytes(m.avail_b) + " still available."
      + (m.tmpfs_b >= 0.5 * GB ? " Temp files are holding " + bytes(m.tmpfs_b) + " of memory." : ""));
    setText(t.meta, "Also " + bytes(m.cache_b) + " of disk cache, freed automatically when needed");
    tileLevel(t, worst(alerts, ALERT_OF.mem));

    t = TILES.swap;
    const swapPct = sw.total_b ? (100 * sw.used_b) / sw.total_b : 0;
    setText(t.num, sw.total_b ? bytes(sw.used_b) : "–");
    setText(t.unit, sw.total_b ? "of " + bytes(sw.total_b) + " in use" : "no swap");
    setWidth(t.fill, swapPct);
    setText(t.meaning, !sw.total_b ? "This PC has no swap space."
      : sw.used_b < 64 * MB ? "Not needed right now: everything fits in memory."
        : Math.round(swapPct) + "% full." + (sw.in_bps > MB ? " Reading back " + rate(sw.in_bps) + ", which slows things down." : ""));
    setText(t.meta, sw.out_bps > MB ? "Moving " + rate(sw.out_bps) + " out of memory"
      : "Swap is overflow memory on disk, used when memory runs short");
    tileLevel(t, worst(alerts, ALERT_OF.swap));

    t = TILES.gpu;
    if (g.ok) {
      setText(t.num, g.util_pct == null ? "–" : Math.round(g.util_pct) + "%");
      setText(t.unit, "busy");
      setWidth(t.fill, g.util_pct);
      setWidth(t.extraFill, (100 * g.vram_used_b) / (g.vram_total_b || 1));
      setText(t.extraText, "Graphics memory: " + bytes(g.vram_used_b) + " of " + bytes(g.vram_total_b) + " in use");
      const big = (g.procs || []).find((p) => p.vram_b >= 300 * MB);
      setText(t.meta, [g.temp_c == null ? null : Math.round(g.temp_c) + " °C", g.power_w == null ? null : Math.round(g.power_w) + " W",
        big ? "most: " + big.name + " " + bytes(big.vram_b) : null].filter(Boolean).join(" · "));
    } else {
      setText(t.num, "–");
      setText(t.unit, "");
      setWidth(t.fill, 0);
      setWidth(t.extraFill, 0);
      setText(t.extraText, "No reading from the graphics card.");
      setText(t.meta, "");
    }
    tileLevel(t, worst(alerts, ALERT_OF.gpu));
  }

  function renderSparks(h, s) {
    if (!h) return;
    const se = h.series || {};
    const pct = (v) => Math.round(v) + "%";
    const mb = (v) => bytes(v * MB);
    TILES.cpu.spark.set(se.cpu_busy_pct, h.t0, h.step_s, 0, 100, pct);
    TILES.mem.spark.set(se.mem_used_mb, h.t0, h.step_s, 0, s.mem.total_b / MB, mb);
    TILES.swap.spark.set(se.swap_used_mb, h.t0, h.step_s, 0, Math.max(1, s.swap.total_b / MB), mb);
    TILES.gpu.spark.set(se.gpu_util_pct, h.t0, h.step_s, 0, 100, pct);
  }

  // ---------------------------------------------------------------- what needs attention

  // Where an alert points: [what to call the place, id of the card that shows it].
  const SECTION = {
    disks: ["Disks", "disks-card"], memory: ["Memory", "tiles"], cpu: ["Processor", "tiles"], gpu: ["Graphics card", "tiles"],
    temps: ["Temperatures", "temps-card"], agents: ["Agents", "agents-card"], leftovers: ["Left behind", "leftovers-card"],
  };
  const REDUCED = matchMedia("(prefers-reduced-motion: reduce)").matches;
  /** No gliding: the person asked the system for less motion, or the Simple look is on. */
  const still = () => REDUCED || !glassLook();
  // The colour phones give the browser's own bar: the backdrop's tint in Glass, the page's own colour in Simple.
  const THEME_COLOR = { ok: "#0a0e19", warn: "#15100a", crit: "#170b0e" };
  const THEME_FLAT = "#0b0e15";
  function paintBrowserBar() {
    $("tc").setAttribute("content", glassLook() ? THEME_COLOR[root.dataset.level] || THEME_COLOR.ok : THEME_FLAT);
  }

  /** "What is wrong. Why, or what to do about it." -> [the first sentence, the rest]. */
  function splitMessage(msg) {
    const m = /^(.+?[.!?])\s+(?=[A-Z])/.exec(msg);
    return m ? [m[1], msg.slice(m[0].length)] : [msg, ""];
  }
  /** Go to the view that has a card, scroll the card into view and outline it once, so the eye lands on it. */
  function reveal(id) {
    const target = id && $(id);
    if (!target) return;
    const there = VIEW_OF[id];
    if (there && there !== view) {
      history.pushState(null, "", "#" + there);       // (no "hashchange" for this: the view is switched right here)
      showView(there, true);
    }
    target.scrollIntoView({ behavior: still() ? "auto" : "smooth", block: "center" });
    notice(target, "flash");
  }
  /** Draw the eye to something once: an effect that plays in the Glass look, and where nothing moves (the
   *  Simple look, or "reduce motion") a still outline that goes after two seconds. */
  function notice(node, effect) {
    if (still()) {
      node.classList.add("marked");
      clearTimeout(node._marked);
      node._marked = setTimeout(() => node.classList.remove("marked"), 2000);
      return;
    }
    node.classList.remove(effect);
    void node.offsetWidth;                    // so it plays again on a second press
    node.classList.add(effect);
  }
  document.addEventListener("animationend", (e) => {      // one-shot effects clean up after themselves
    if (e.target instanceof Element) e.target.classList.remove("flash", "enter");
  });

  /** The problems, above whichever view is open. One line each: what is wrong, where, for how long, and a button
   *  that shows the place. A line opens to say why and what to do about it; a critical one starts open. */
  function renderAlerts(s) {
    const hl = s.health;
    if (root.dataset.level !== hl.level) {
      root.dataset.level = hl.level;          // tints the backdrop (Glass look)
      paintBrowserBar();
    }
    setText($("headline"), hl.headline);
    $("banner").hidden = hl.alerts.length === 0;
    sync($("alerts"), hl.alerts, (a) => a.id, () => {
      const li = el("li", "alert");
      li._box = el("details");
      const line = el("summary");
      li._slot = el("span", "icon-slot");
      li._level = el("span", "sr");
      li._title = el("span", "alert-title");
      li._meta = el("span", "alert-meta");
      li._show = el("button", "alert-show");
      li._show.type = "button";
      li._show.append(document.createTextNode("Show"), glyph("right"));
      li._show.addEventListener("click", (e) => { e.preventDefault(); reveal(li._target); });
      line.append(li._slot, li._level, li._title, li._meta, li._show, glyph("chevron", "glyph alert-more"));
      line.addEventListener("click", (e) => { if (li.classList.contains("plain")) e.preventDefault(); });
      li._body = el("div", "alert-body");
      li._detail = el("p", "alert-detail");
      li._body.appendChild(li._detail);
      li._box.append(line, li._body);
      li.appendChild(li._box);
      return li;
    }, (li, a) => {
      li.classList.toggle("lv-warn", a.level === "warn");
      li.classList.toggle("lv-crit", a.level === "crit");
      setIcon(li._slot, a.level);
      setText(li._level, LEVEL_WORD[a.level] + ": ");
      const place = SECTION[a.section];
      li._target = place ? place[1] : null;
      li._show.hidden = !place;
      if (place) setAttr(li._show, "aria-label", "Show " + place[0]);
      const age = s.ts - a.since;
      setText(li._meta, [place ? place[0] : "", !a.since ? "" : age < 90 ? "just now" : "for " + longDur(age)].filter(Boolean).join(" · "));
      const [title, rest] = splitMessage(a.msg);
      setText(li._title, title);
      setText(li._detail, rest);
      li._detail.hidden = !rest;
      if (a.cmd && !li._fix) {
        li._fix = el("div", "alert-fix");
        li._cmd = commandBox(a.cmd);
        li._fix.append(el("span", "alert-fix-label", "To fix it, run this in a terminal:"), li._cmd);
        li._body.appendChild(li._fix);
      }
      if (li._fix) { if (a.cmd) setText(li._cmd._code, a.cmd); li._fix.hidden = !a.cmd; }
      const more = !!rest || !!a.cmd;
      li.classList.toggle("plain", !more);        // nothing more to say: the line does not open
      if (!li._seen) { li._seen = true; li._box.open = more && a.level === "crit"; }
    });
    if (said.level !== hl.level || said.headline !== hl.headline) {
      // Read out once when the verdict changes, not with every number that moves.
      if (said.headline) say(hl.headline);
      said.level = hl.level;
      said.headline = hl.headline;
    }
    renderTab(s);
  }
  const said = { level: "", headline: "" };
  /** The words on the browser's tab and its icon. All that a tab in the background keeps up to date. */
  function renderTab(s) {
    const hl = s.health;
    const mark = hl.level === "ok" ? "✓" : hl.level === "warn" ? "▲" : "✕";
    const title = mark + " " + hl.headline + " · " + APP;
    if (document.title !== title) document.title = title;
    window.lamIcon(s);                      // tab.js: the mark, plus who is waiting and how the PC is
  }

  // ---------------------------------------------------------------- disks

  function renderDisks(s) {
    const alerts = s.health.alerts;
    const disks = s.disks.filter((d) => !d.is_ram);
    setText($("disks-note"), "Files in /tmp are held in memory, so they are counted under Memory");
    sync($("disks"), disks, (d) => d.mount, () => {
      const row = el("div", "disk");
      const top = el("div", "disk-top");
      row._name = el("span", "disk-name");
      row._free = el("span", "disk-free");
      top.append(row._name, row._free);
      row._meter = el("div", "meter");
      row._fill = el("i");
      row._meter.appendChild(row._fill);
      row._sub = el("div", "disk-sub");
      row.append(top, row._meter, row._sub);
      return row;
    }, (row, d) => {
      row._name.replaceChildren(document.createTextNode(d.label),
        ...(d.label !== d.mount ? [el("span", "muted", d.mount)] : []));
      setText(row._free, bytes(d.avail_b) + " free of " + bytes(d.total_b));
      const lv = worst(alerts, (a) => a.id.endsWith(":" + d.mount) && a.section === "disks");
      setClass(row._meter, "meter" + (lv !== "ok" ? " lv-" + lv : ""));
      setWidth(row._fill, d.used_pct);
      row._meter.title = Math.round(d.used_pct) + "% full";
      const sub = [];
      if (d.eta_s) sub.push(chip(d.eta_s < 8 * 3600 ? "crit" : d.eta_s < 48 * 3600 ? "warn" : "info", "Full in about " + longDur(d.eta_s) + " at this pace"));
      if (d.change_24h_b != null && Math.abs(d.change_24h_b) >= 0.2 * GB) sub.push(el("span", null, signedBytes(d.change_24h_b) + " free space in 24 h"));
      if (d.change_1h_b != null && Math.abs(d.change_1h_b) >= 0.5 * GB) sub.push(el("span", null, signedBytes(d.change_1h_b) + " in the last hour"));
      else if (d.change_1h_b == null && d.change_10m_b != null && Math.abs(d.change_10m_b) >= 0.3 * GB) sub.push(el("span", null, signedBytes(d.change_10m_b) + " in the last 10 minutes"));
      if (d.write_bps > MB) sub.push(el("span", null, "writing " + rate(d.write_bps)));
      if (!sub.length) sub.push(el("span", "muted", d.change_24h_b != null ? "Steady"
        : d.change_1h_b != null ? "Steady over the last hour" : "Collecting a trend…"));
      const sig = sub.map((n) => n.textContent).join("|");
      if (row._sig !== sig) { row._sig = sig; row._sub.replaceChildren(...sub); }
      row.classList.toggle("has-news", !!d.eta_s || lv !== "ok");
    });
  }

  // ---------------------------------------------------------------- agents and terminals: one table

  // How Claude Code names the kinds of sub-agent, in words for the page.
  const SUB_KIND = { "general-purpose": "General", fork: "Fork", "workflow-subagent": "Workflow" };
  // A cloud session's state (told from its git branch on GitHub) -> the look of the state pill.
  const CLOUD_LOOK = { starting: "st-working", working: "st-working", quiet: "st-unknown", finished: "st-idle",
    gone: "st-unknown", unknown: "st-unknown" };
  const CLOUD_DONE = new Set(["finished", "gone"]);

  /** A symbol button that opens another site in a new tab. */
  function outLink(href, name, title) {
    const a = el("a", "ib");
    a.href = href;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    a.title = title;
    a.setAttribute("aria-label", title);
    a.appendChild(glyph(name));
    return a;
  }

  function tokenCount(n) {
    if (n >= 1e9) return (n / 1e9).toFixed(1) + "B";
    if (n >= 1e8) return Math.round(n / 1e6) + "M";
    if (n >= 1e6) return (n / 1e6).toFixed(1) + "M";
    if (n >= 1e4) return Math.round(n / 1e3) + "k";
    if (n >= 1e3) return (n / 1e3).toFixed(1) + "k";
    return String(n);
  }
  /** A model's id as its name: "claude-opus-5-5" -> "Opus 5.5". Anything that is not shaped like that stays as it is. */
  function modelName(id) {
    id = id || "";
    let m = /^claude-([a-z]+)-(\d+)(?:-(\d{1,2}))?(?!\d)/.exec(id);
    if (!m) {
      m = /^claude-(\d+)(?:-(\d{1,2}))?-([a-z]+)/.exec(id);       // the older order: claude-3-5-sonnet
      if (m) m = [m[0], m[3], m[1], m[2]];
    }
    return m ? m[1][0].toUpperCase() + m[1].slice(1) + " " + m[2] + (m[3] ? "." + m[3] : "") : id;
  }
  /** What a row is called: its terminal's name, which is what tmux and the tabs call it, or else the agent's. */
  const rowName = (a, x) => (x ? x.name : a.term ? a.term.session : a.label);

  /** One row per agent and per terminal: an agent in a tmux session, an agent outside tmux, and a tmux session
   *  with no agent in it. The agents come as the monitor sorts them (waiting for you first, then working, then
   *  idle); each one's sub-agents follow it as lighter rows; the terminals with no agent come last. */
  function renderAgents(s) {
    const t = s.terminals || { sessions: [] };
    const may = terminalRights(s);
    const sessions = may.canType || may.canWatch ? t.sessions || [] : [];       // a device that may not use terminals sees agents only
    const byName = new Map(sessions.map((x) => [x.name, x]));
    const cloudLive = new Map();          // agent id -> how many cloud sessions it launched are still at it
    for (const x of s.cloud || []) if (x.under && !CLOUD_DONE.has(x.state)) cloudLive.set(x.under, (cloudLive.get(x.under) || 0) + 1);
    const rows = [], used = new Set();
    for (const a of s.agents) {
      const x = (a.term && byName.get(a.term.session)) || null;
      if (x) used.add(x.name);
      rows.push({ id: "a:" + a.id, a, x });
      for (const sub of a.subagents || []) rows.push({ id: "a:" + a.id + "/sub/" + sub.id, sub, of: a, x });
    }
    let bare = 0;
    for (const x of sessions) if (!used.has(x.name)) { rows.push({ id: "t:" + x.name, a: null, x }); bare++; }

    const n = s.agent_counts, idle = n.total - n.working - n.waiting;
    setText($("agents-line"), [n.waiting ? n.waiting + " waiting for you" : "", n.working ? n.working + " working" : "",
      idle > 0 ? idle + " idle" : "", bare ? bare + (bare === 1 ? " terminal with no agent" : " terminals with no agent") : ""]
      .filter(Boolean).join(" · ") || "No agents are running");
    const none = rows.length === 0;
    $("agents-empty").hidden = !none;
    $("agents-card").classList.toggle("is-bare", none);
    if (none && !hintBuilt) {
      hintBuilt = true;
      $("agents-empty").appendChild(commandBox("tmux new -s work"));
    }
    const note = sessions.length && !t.live && me.type === 200 ? "Typing is off: run ./install-terminal.sh in the lelelilo-agents-manager folder." : "";
    setText($("terms-note"), note);
    $("terms-note").hidden = !note;

    sync($("agents-body"), rows, (r) => r.id, () => {
      const tr = el("div", "tr");
      const c = tr._c = {};
      for (const key of ["name", "state", "doing", "model", "ctx", "act"]) tr.appendChild(c[key] = el("div", "c-" + key));
      tr._orb = el("span", "orb");
      const box = el("div", "name-box"), top = el("div", "name-top");
      tr._name = el("button", "name");            // the way to its summary from the keyboard; a press anywhere on the row does the same
      tr._name.type = "button";
      tr._saved = savedMark();
      tr._tag = el("span", "tag");
      tr._cloud = el("a", "cloud-chip");
      tr._cloud.href = "#cloud";
      tr._cloudN = el("span");
      tr._cloud.append(glyph("cloud"), tr._cloudN);
      top.append(tr._name, tr._saved, tr._tag, tr._cloud);
      tr._title = el("div", "name-sub");
      box.append(top, tr._title);
      c.name.append(tr._orb, box);
      tr._pill = el("span", "state");
      tr._word = el("span");
      tr._pill.append(el("span", "mark"), tr._word);
      tr._time = el("span", "state-time");
      c.state.append(tr._pill, tr._time);
      tr.addEventListener("click", (e) => {
        if (e.target.closest("a, button:not(.name)")) return;
        if (!e.target.closest(".name") && String(getSelection())) return;        // selecting text is not a press
        if (tr._open) tr._open();
      });
      return tr;
    }, (tr, r) => {
      const c = tr._c, x = r.x;
      if (r.sub) {
        // A sub-agent runs inside its agent's own process, so there is no processor or memory figure of its own.
        // What is known: what it was asked, its kind, the tool it is waiting on, its own context.
        const sub = r.sub;
        tr.classList.add("sub");
        setClass(tr._orb, "orb st-working");
        setText(tr._name, sub.what || "Sub-agent");
        setTitle(tr._name, "A sub-agent that " + rowName(r.of, x) + " is running");
        tr._saved.hidden = tr._cloud.hidden = true;
        setText(tr._tag, sub.kind ? SUB_KIND[sub.kind] || sub.kind : "");
        tr._tag.hidden = !sub.kind;
        setText(tr._title, "");
        setClass(tr._pill, "state st-working");
        setText(tr._word, "Working");
        const quiet = s.ts - sub.active;
        setText(tr._time, quiet >= 90 ? "quiet " + dur(quiet) : "");
        setText(c.doing, sub.doing || "thinking");
        setTitle(c.doing, sub.doing ? "The tool it is waiting on" : "No tool is running for it: it is reading a result or writing");
        setText(c.model, "");
        setText(c.ctx, sub.ctx ? tokenCount(sub.ctx) : "");
        setTitle(c.ctx, sub.ctx ? "Tokens in this sub-agent's own conversation right now" : "");
        tr._open = () => sheetShow(sessionJob("info", x ? x.name : "", r.of.id));
        return;
      }
      const a = r.a, state = a ? a.state : "none", name = rowName(a, x);
      tr.classList.toggle("is-waiting", state === "waiting");
      tr.classList.toggle("nested", !!(a && a.parent));
      setClass(tr._orb, "orb st-" + state);
      setText(tr._name, name);
      setSavedMark(tr._saved, x ? x.saved : a.saved ? "yes" : null, s);
      setText(tr._tag, a && a.kind === "codex" ? "Codex" : x && x.emdash ? "Emdash" : "");
      tr._tag.hidden = !tr._tag.textContent;
      const clouds = a ? cloudLive.get(a.id) || 0 : 0;
      tr._cloud.hidden = !clouds;
      if (clouds) {
        setText(tr._cloudN, clouds);
        const about = clouds + (clouds === 1 ? " cloud session it launched is" : " cloud sessions it launched are") + " still running";
        setTitle(tr._cloud, about);
        setAttr(tr._cloud, "aria-label", about);
      }
      // The agent's project is usually the terminal's own name, so the conversation's title says more.
      setText(tr._title, a ? a.title || (a.label !== name ? a.label : "") : "");
      setClass(tr._pill, "state st-" + state);
      const word = a ? STATE_WORD[a.state] || "Running" : "No agent";
      setText(tr._word, word);
      setText(tr._time, a && a.state !== "working" && a.state_since ? dur(s.ts - a.state_since) : "");
      let doing = "", ctx = "";
      if (!a) doing = "running " + (x.cmd || "a shell");
      else {
        const told = a.state_text || "";
        const detail = told.startsWith(word) ? told.slice(word.length).replace(/^[:,]?\s*/, "") : told;
        const subs = (a.subagents || []).length;
        doing = [detail, a.doing.map((d) => d.name + (d.n > 1 ? " ×" + d.n : "")).join(", "),
          a.helpers ? a.helpers + " detached helper" + (a.helpers > 1 ? "s" : "") : "",
          subs ? subs + (subs > 1 ? " sub-agents" : " sub-agent") : ""].filter(Boolean).join(" · ");
        if (doing) doing = doing[0].toUpperCase() + doing.slice(1);
        const k = a.tokens;
        ctx = k && k.ctx ? tokenCount(k.ctx) : !k && a.kind === "claude" && a.state !== "unknown" ? "counting…" : "";
      }
      setText(c.doing, doing);
      setTitle(c.doing, doing);
      setText(c.model, a ? modelName(a.model) : "");
      setTitle(c.model, (a && a.model) || "");
      setText(c.ctx, ctx);
      setTitle(c.ctx, k_title(ctx));
      // The two ways in, the same pair wherever a terminal can be reached from: an eye, then a keyboard.
      const open = !!x && !!x.openable;
      const sig = [x ? x.name : "", open && may.canWatch, open && may.canType, state === "waiting"].join("|");
      if (tr._sig !== sig) {
        tr._sig = sig;
        const bits = [];
        if (open && may.canWatch) bits.push(wayIn("view", x.name, false));
        if (open && may.canType) bits.push(wayIn("type", x.name, state === "waiting"));
        if (!x) {
          const no = el("span", "no-tmux", "not in tmux");
          no.title = "Not started inside tmux, so it cannot be opened from here";
          bits.push(no);
        }
        c.act.replaceChildren(...bits);
      }
      setTitle(tr._name, "About " + name + ": summary" + (may.canManage && open && !x.emdash ? ", rename, close" : ""));
      tr._open = () => sheetShow(sessionJob("info", x ? x.name : "", a ? a.id : ""));
    });

    const ended = s.ended || [];
    $("ended-box").hidden = ended.length === 0;
    setText($("ended-summary"), "Ended in the last 24 hours (" + ended.length + ")");
    sync($("ended"), ended, (e) => e.id + ":" + e.ended, () => el("li"), (li, e) => {
      setText(li, e.label + (e.title ? " (" + e.title + ")" : "") + " ended " + when(e.ended) + " after " + longDur(e.ran_s));
    });
  }
  let hintBuilt = false;
  const k_title = (ctx) => (ctx && ctx !== "counting…" ? "Tokens in this conversation right now, read from its transcript" : "");

  // ---------------------------------------------------------------- cloud sessions
  // Claude Code sessions started in the cloud from this PC with the cloud-subagents skill. They run on Anthropic's
  // machines, so there is no processor or memory figure: what is known comes from each one's git branch on GitHub.

  function renderCloud(s) {
    const all = s.cloud || [];
    const live = all.filter((x) => !CLOUD_DONE.has(x.state));
    const done = all.filter((x) => CLOUD_DONE.has(x.state)).sort((p, q) => q.worked - p.worked);
    const SHOWN = 40;
    setText($("cloud-line"), [live.length ? live.length + " running" : "", done.length ? done.length + " finished" : ""]
      .filter(Boolean).join(" · ") || "Nothing in the cloud");
    $("cloud-run").hidden = !live.length;
    $("cloud-done").hidden = !done.length;
    $("cloud-empty").hidden = all.length > 0;
    setText($("cloud-done-note"), done.length > SHOWN ? "the " + SHOWN + " worked on most recently" : "most recent first");
    const agents = new Map(s.agents.map((a) => [a.id, a]));
    const fill = (host, items) => sync(host, items, (x) => x.id, () => {
      const row = el("div", "cloud-row");
      const main = el("div", "cloud-main"), top = el("div", "cloud-top");
      row._name = el("span", "cloud-name");
      row._pill = el("span", "state");
      row._word = el("span");
      row._pill.append(el("span", "mark"), row._word);
      row._time = el("span", "state-time");
      top.append(row._name, row._pill, row._time);
      row._sub = el("div", "cloud-sub");
      row._last = el("div", "cloud-last");
      main.append(top, row._sub, row._last);
      row._act = el("div", "cloud-act");
      row.append(main, row._act);
      return row;
    }, (row, x) => {
      const by = x.under ? agents.get(x.under) : null;
      setText(row._name, x.task || "Cloud session");
      setClass(row._pill, "state " + (CLOUD_LOOK[x.state] || "st-unknown"));
      setText(row._word, x.word);
      setText(row._time, x.since ? (x.state === "finished" ? dur(s.ts - x.since) + " ago" : dur(s.ts - x.since)) : "");
      const from = by ? "from " + rowName(by, null) : "";
      const sig = [x.title, x.env, x.model, x.effort, x.url, x.branch_url, x.state === "gone", from].join("|");
      if (row._sig !== sig) {
        row._sig = sig;
        const bits = [];
        if (x.title && x.title !== x.task) bits.push(el("span", null, x.title));
        if (from) bits.push(el("span", "tag", from));
        if (x.env) bits.push(el("span", "tag", x.env));
        if (x.model) bits.push(el("span", "tag", modelName(x.model) + (x.effort ? " · " + x.effort : "")));
        row._sub.replaceChildren(...bits);
        row._sub.hidden = !bits.length;
        row.title = by ? "A cloud session that " + rowName(by, null) + " launched or last sent a message to"
          : "A cloud session launched from this PC by a session that is not running here now";
        const ways = [outLink(x.url, "external", "Open this cloud session on claude.ai")];
        if (x.branch_url && x.state !== "gone") ways.push(outLink(x.branch_url, "branch", "Its branch on GitHub: " + x.branch));
        row._act.replaceChildren(...ways);
      }
      // The last look at GitHub failed: what is shown is what it saw before, and that is said at once.
      const trouble = x.trouble ? "Can't reach GitHub · last checked " + (x.checked ? dur(s.ts - x.checked) + " ago" : "never") : "";
      const last = x.last_commit;
      setText(row._last, trouble || [x.note, last ? "Last commit: " + last.subject + " · " + dur(s.ts - last.at) + " ago" : "",
        x.commits != null && last ? x.commits + (x.commits === 1 ? " commit" : " commits") : ""].filter(Boolean).join(" · "));
      setTitle(row._last, x.trouble || "");
      row._last.classList.toggle("trouble", !!x.trouble);
    });
    fill($("cloud-run-list"), live);
    fill($("cloud-done-list"), done.slice(0, SHOWN));
  }

  // ---------------------------------------------------------------- the two ways into a tmux session

  function terminalUrl(session) { return "/terminal?s=" + encodeURIComponent(session); }       // open it and type
  function watchUrl(session) { return "/watch?s=" + encodeURIComponent(session); }             // view only
  /** One of the two ways in, as a round button that is only a symbol: an eye to view the session without typing,
   *  a keyboard to open it and type. The same pair, in that order, wherever a session can be reached from.
   *  `gold` marks the one to press now (an agent in it is waiting for you). It says what it is on hover. */
  function wayIn(kind, session, gold) {
    const view = kind === "view";
    const a = el("a", "ib" + (gold ? " primary" : ""));          // not "icon": that class is the status icons'
    a.href = view ? watchUrl(session) : terminalUrl(session);
    a.title = view ? "View " + session + ": look, without typing" : "Open " + session + ": type in it";
    a.setAttribute("aria-label", a.title);
    a.appendChild(glyph(view ? "eye" : "keyboard"));
    return a;
  }
  {
    const old = /^#watch=([A-Za-z0-9_.-]{1,64})$/.exec(location.hash);       // an address saved from an earlier version
    if (old) location.replace(watchUrl(old[1]));
  }

  // ---------------------------------------------------------------- terminals (tmux sessions)

  /** A line icon from the sprite at the top of index.html, drawn in the text colour. */
  function glyph(name, cls) {
    const svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("class", cls || "glyph");
    svg.setAttribute("aria-hidden", "true");
    const use = document.createElementNS(SVG_NS, "use");
    use.setAttribute("href", "#g-" + name);
    svg.appendChild(use);
    return svg;
  }

  // ---------------------------------------------------------------- starting, renaming and closing terminals
  // The Agents Manager's own server only reads. These three things are done by the terminal service (ttyd running
  // terminal/attach.sh), the same part that lets you type. This page asks it over the connection the Agents Manager
  // already carries under /tty, so whoever may type may ask, and nobody else.

  /** One request to the terminal service. -> { ok, text }: the name it settled on, or why it refused. */
  function terminalService(args, waitMs) {
    return new Promise((resolve) => {
      let said = "", settled = false, ws = null, opened = false;
      const finish = (ok, text) => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        try { if (ws) ws.close(); } catch (e) { /* already closed */ }
        resolve({ ok, text });
      };
      const timer = setTimeout(() => finish(false, "The terminal service did not answer."), waitMs || 8000);
      try {
        const query = args.map((a) => "arg=" + encodeURIComponent(a)).join("&");
        ws = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/tty/ws?" + query, ["tty"]);
      } catch (e) { return finish(false, "This browser could not reach the terminal service."); }
      ws.binaryType = "arraybuffer";
      ws.onopen = () => { opened = true; ws.send(new TextEncoder().encode(JSON.stringify({ AuthToken: "", columns: 120, rows: 24 }))); };
      ws.onmessage = (ev) => {
        const data = new Uint8Array(ev.data);
        if (data[0] !== 48) return;                 // "0" marks what the script printed; titles and settings are not for us
        said += new TextDecoder().decode(data.subarray(1));
        const line = /LAM-(OK|ERROR) ([^\r\n]*)\r?\n/.exec(said);
        if (line) finish(line[1] === "OK", line[2]);
      };
      // Reached, then closed without a word: the service is running, and what was asked may have been done all the same.
      ws.onclose = () => finish(false, opened ? "The terminal service closed without an answer. Check before you try again: it may have been done."
        : "The terminal service is not answering. Is it running?");
    });
  }

  const sheet = $("sheet");
  const NEW_NAME = /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/;        // no dots: tmux turns them into "_", so the name would not be found again
  const GO_WORD = { new: "Create and open", rename: "Rename", close: "Close terminal", update: "Update now" };
  let sheetJob = null;                // { kind: "new" | "rename" | "close" | "info", name, busy, facts, ... }

  /** What this device may do with terminals right now. */
  function terminalRights(s) {
    const t = (s && s.terminals) || {};
    const canType = !!t.live && me.type !== 404 && me.type !== 403;
    return { canType, canWatch: me.watch !== 404 && me.watch !== 403, canManage: canType && me.type === 200 };
  }
  /** The facts about a session that do not need to be on screen all the time. */
  function sessionInfo(x) {
    if (!x.w) return "";
    return x.w + "×" + x.h + (x.windows > 1 ? " · " + x.windows + " windows" : "")
      + (x.attached ? " · open in " + x.attached + (x.attached === 1 ? " place" : " places") : " · not open anywhere");
  }
  /** A status as a pill: the mark, the word, and for how long. The same pill in the Agents table, in each
   *  terminal's row and in its summary. */
  function statePill(state, word, since) {
    const p = el("span", "state st-" + state);
    p._word = el("span", null, word);
    p._since = el("span", "state-for", since || "");
    p.append(el("span", "mark"), p._word, p._since);
    return p;
  }
  /** The summary of a terminal, from what the page already knows:
   *  the status, the conversation's title, a few numbers (stats) and a few longer facts (rows). */
  function sessionFacts(x, a, ts, kept) {
    const f = { state: a ? a.state : "none", word: a ? STATE_WORD[a.state] || "Running" : "No agent", since: "", detail: "",
      title: "", stats: [], rows: [] };
    const stat = (label, value) => { if (value) f.stats.push([label, value]); };
    if (a) {
      const said = a.state_text || "";
      f.detail = said.startsWith(f.word) ? said.slice(f.word.length).replace(/^[:,]?\s*/, "") : said;
      if (f.detail) f.detail = f.detail[0].toUpperCase() + f.detail.slice(1);
      f.since = a.state !== "working" && a.state_since ? "for " + longDur(ts - a.state_since) : "";
      f.title = a.title || "";
      stat("Agent", a.kind === "codex" ? "Codex" : "Claude Code");
      stat("Model", modelName(a.model));
      stat("Context", a.tokens && a.tokens.ctx ? tokenCount(a.tokens.ctx) + " tokens" : "");
      stat("Running for", longDur(ts - a.started));
      stat("Processor", a.cpu_cores >= 0.05 ? cores(a.cpu_cores) : "");
      stat("Memory", a.mem_b ? bytes(a.mem_b) + (a.swap_b > 50 * MB ? " + " + bytes(a.swap_b) + " in swap" : "") : "");
      stat("Graphics memory", a.vram_b > MB ? bytes(a.vram_b) : "");
      stat("Temp files", a.tmp_b > MB ? bytes(a.tmp_b) : "");
      if (a.folder) f.rows.push(["Folder", a.folder, "path", a.branch]);
      const doing = [a.doing.map((d) => d.name + (d.n > 1 ? " ×" + d.n : "")).join(", "),
        a.helpers ? a.helpers + " detached helper" + (a.helpers > 1 ? "s" : "") : ""].filter(Boolean).join(" · ");
      if (doing) f.rows.push(["Doing now", doing]);
      const subs = (a.subagents || []).map((x) => (x.what || "Sub-agent") + (x.kind ? " (" + (SUB_KIND[x.kind] || x.kind) + ")" : ""));
      if (subs.length) f.rows.push(["Sub-agents", subs.join(" · ")]);
      const clouds = ((snap && snap.cloud) || []).filter((c) => c.under === a.id).map((c) => c.task + " (" + c.word.toLowerCase() + ")");
      if (clouds.length) f.rows.push(["Cloud sessions", clouds.join(" · ")]);
    } else f.detail = "running " + (x.cmd || "a shell");
    const where = [x.emdash ? "started by Emdash" : "", sessionInfo(x)].filter(Boolean).join(" · ");
    if (where) f.rows.push(["Terminal", where]);
    if (x.saved && kept) f.rows.push(["Saved", when(kept.ts) + (x.saved === "yes" ? (a ? ", with this conversation" : "")
      : x.saved === "other" ? ", with something else than what is here now. " + savedOtherHint(snap)
        : x.saved === "shell" ? ", as a terminal only: the agent running in it is not saved."
          : ". The conversation saved with it is not running here now.")]);
    return f;
  }
  /** The summary as page content: the status line, a grid of small numbers, then the longer facts. */
  function infoParts(f) {
    const head = el("div", "info-head");
    head.appendChild(statePill(f.state, f.word, f.since));
    if (f.detail) head.appendChild(el("span", "info-detail", f.detail));
    const parts = [head];
    if (f.stats.length) {
      const dl = el("dl", "info-stats");
      for (const [label, value] of f.stats) {
        const cell = el("div", "info-stat");
        cell.append(el("dt", null, label), el("dd", null, value));
        dl.appendChild(cell);
      }
      parts.push(dl);
    }
    if (f.rows.length) {
      const dl = el("dl", "info-rows");
      for (const [label, value, cls, tag] of f.rows) {
        const dd = el("dd", cls || null, value);
        if (tag) dd.appendChild(el("span", "tag", tag));
        dl.append(el("dt", null, label), dd);
      }
      parts.push(dl);
    }
    return parts;
  }
  /** Fill the summary with the last thing asked and the last answer, read from the conversation's record. */
  async function sessionLastWords(job) {
    const cut = (t) => { t = t.replace(/\s+/g, " ").trim(); return t.length > 320 ? t.slice(0, 320).trimEnd() + " …" : t; };
    try {
      const r = await fetch("/api/conversation?session=" + encodeURIComponent(job.session), { cache: "no-store" });
      if (!r.ok || sheetJob !== job) return;
      const items = (await r.json()).items || [];
      if (sheetJob !== job) return;
      const last = (role) => { for (let i = items.length - 1; i >= 0; i--) if (items[i].r === role) return items[i]; return null; };
      const asked = last("you"), answered = last("agent");
      if (!asked && !answered) return;
      const said = (who, text, cls) => {
        const box = el("div", "info-said " + cls);
        box.append(el("div", "info-who", who), el("div", "info-text", text));
        return box;
      };
      const talk = el("div", "info-talk");
      talk.appendChild(el("h3", null, "Last exchange"));
      if (asked) talk.appendChild(said("You asked", cut(asked.t), "you"));
      if (answered) talk.appendChild(said("It answered", cut(answered.t), "agent"));
      $("sheet-talk").replaceChildren(talk);
      $("sheet-talk").hidden = false;
    } catch (e) { /* the summary stands without it */ }
  }
  /** What is known right now about a session someone is about to rename or close. */
  function sessionJob(kind, name, agentId) {
    const x = (name && ((snap && snap.terminals.sessions) || []).find((it) => it.name === name)) || {};
    // The agent the row was about; else the one the terminal names. (An agent outside tmux has no terminal at all.)
    const a = (agentId && snap.agents.find((it) => it.id === agentId)) || (x.agent && snap.agents.find((it) => it.id === x.agent)) || null;
    const busy = !a ? "" : a.state === "working" ? "An agent is working in it right now."
      : a.state === "waiting" ? "An agent in it is waiting for you." : "An agent is open in it.";
    const may = terminalRights(snap);
    return { kind, name: name || (a ? a.label : ""), session: name, agentId: a ? a.id : "", busy,
      facts: sessionFacts(x, a, snap ? snap.ts : 0, snap && snap.terminals.saved),
      record: !!name && !!a && a.kind === "claude" && may.canWatch,
      canType: may.canType && !!x.openable, canWatch: may.canWatch && !!x.openable, canManage: may.canManage && !x.emdash && !!x.openable,
      keep: !!x.keep };
  }
  const NEW_TEXT = "A new tmux session that starts in your home folder (~). Give it a name: that is how you will find it here and in tmux.";
  const PROJECT_TEXT = "A new tmux session in a new folder of ~/Projects, named like it, with Claude Code started there. "
    + "Give it a name: that is how you will find it here, in tmux and in Projects.";
  /** New terminal: what the sheet says, and which folder the tick box would make, as the name is typed. */
  function sheetProjectShow() {
    if (!sheetJob || sheetJob.kind !== "new") return;
    const name = $("sheet-name").value.trim();
    setText($("sheet-project-path"), "~/Projects/" + (name || "…"));
    setText($("sheet-text"), $("sheet-project").checked ? PROJECT_TEXT : NEW_TEXT);
  }
  function sheetError(text) {
    $("sheet-error").hidden = !text;
    setText($("sheet-error"), text);
    if (text) $("sheet-error").scrollIntoView({ block: "nearest" });
  }
  function sheetShow(job) {
    sheetJob = job;
    const typing = job.kind === "new" || job.kind === "rename";
    const input = $("sheet-name"), go = $("sheet-go");
    sheetError("");
    $("sheet-choices").hidden = job.kind !== "info";
    $("sheet-info").hidden = job.kind !== "info";
    $("sheet-info").replaceChildren();
    $("sheet-talk").replaceChildren();
    $("sheet-talk").hidden = true;
    if (job.kind === "info") {                  // the summary, then everything that can be done with it, in words
      job.shown = JSON.stringify([job.facts, job.canType, job.canWatch, job.canManage]);      // see sheetFollow()
      $("sheet-info").append(...infoParts(job.facts));
      if (job.record) sessionLastWords(job);
      $("sheet-pick-open").hidden = !job.canType;
      $("sheet-pick-view").hidden = !job.canWatch;
      $("sheet-pick-open").href = terminalUrl(job.name);
      $("sheet-pick-view").href = watchUrl(job.name);
      $("sheet-pick-rename").hidden = $("sheet-pick-close").hidden = !job.canManage;
    }
    $("sheet-field").hidden = !typing;
    $("sheet-project-row").hidden = job.kind !== "new";
    $("sheet-project").checked = false;           // a folder and Claude only when asked for, each time
    go.hidden = job.kind === "info";
    go.disabled = false;
    setClass(go, "btn " + (job.kind === "close" ? "danger" : "primary"));
    setText(go, GO_WORD[job.kind] || "");
    setText($("sheet-title"), job.kind === "new" ? "New terminal" : job.kind === "rename" ? "Rename " + job.name
      : job.kind === "close" ? "Close " + job.name + "?" : job.kind === "update" ? "Update this PC?" : job.name);
    setText($("sheet-cancel"), job.kind === "info" ? "Done" : "Cancel");
    setText($("sheet-text"), job.kind === "new" ? NEW_TEXT
      : job.kind === "close" ? "This ends the tmux session and everything running in it." + (job.busy ? " " + job.busy : "")
        + (job.keep ? " Its conversation stays under Past terminals, where you can bring it back."
          : " Nothing in it can be brought back afterwards.")
        : job.kind === "update" ? "Installs every update (system packages, snaps, Claude Code, Codex, hf and the other tools), "
          + "then removes what is no longer needed. It runs on its own, so you can close this page, and nothing restarts by itself."
          + (snap && snap.update && snap.update.setup !== "ok" ? " Until the one-time setup is done, system packages and snaps are skipped." : "")
        : job.kind === "info" ? job.facts.title : "");          // under a terminal's name: the title of its conversation
    setText($("sheet-label"), job.kind === "rename" ? "New name" : "Name");
    input.value = job.kind === "rename" ? job.name : "";
    sheetProjectShow();
    if (!sheet.open) sheet.showModal();
    if (typing) { input.focus(); input.select(); } else if (job.kind === "close" || job.kind === "update") $("sheet-cancel").focus();
  }
  $("sheet-cancel").addEventListener("click", () => sheet.close());
  sheet.addEventListener("close", () => { sheetJob = null; });
  /** A terminal's summary, while it is open, follows every refresh: its status, numbers and buttons are what is
   *  true now, and it closes by itself when its terminal is gone. Before, it showed the moment it was opened. */
  function sheetFollow() {
    const job = sheetJob;
    if (!job || job.kind !== "info" || !sheet.open) return;
    const there = job.session ? ((snap.terminals && snap.terminals.sessions) || []).some((x) => x.name === job.session)
      : snap.agents.some((a) => a.id === job.agentId);
    if (!there) return sheet.close();
    const now = sessionJob("info", job.session, job.agentId);
    const shown = JSON.stringify([now.facts, now.canType, now.canWatch, now.canManage]);
    if (shown === job.shown) return;
    Object.assign(job, now, { shown });
    $("sheet-info").replaceChildren(...infoParts(job.facts));
    setText($("sheet-text"), job.facts.title);
    $("sheet-pick-open").hidden = !job.canType;
    $("sheet-pick-view").hidden = !job.canWatch;
    $("sheet-pick-rename").hidden = $("sheet-pick-close").hidden = !job.canManage;
  }
  /** A press outside a sheet closes it. One on its edge, or a text selection dragged out of a field, does not:
   *  both land on the dialog itself, so where the press began and ended is what tells them apart. */
  function closesOutside(dialog) {
    let pressedOutside = false;
    const outside = (e) => {
      const r = dialog.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    dialog.addEventListener("pointerdown", (e) => { pressedOutside = e.target === dialog && outside(e); });
    dialog.addEventListener("click", (e) => {
      if (pressedOutside && e.target === dialog && outside(e)) dialog.close();
      pressedOutside = false;
    });
  }
  closesOutside(sheet);
  $("sheet-pick-rename").addEventListener("click", () => sheetShow(Object.assign({}, sheetJob, { kind: "rename" })));
  $("sheet-pick-close").addEventListener("click", () => sheetShow(Object.assign({}, sheetJob, { kind: "close" })));
  $("term-new").addEventListener("click", () => sheetShow({ kind: "new" }));
  $("sheet-name").addEventListener("input", sheetProjectShow);
  $("sheet-project").addEventListener("change", sheetProjectShow);
  $("sheet-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const job = sheetJob, go = $("sheet-go");
    if (!job || job.kind === "info" || go.disabled) return;
    const name = $("sheet-name").value.trim();
    if (job.kind === "update") { sheetError(""); go.disabled = true; return startUpdate(go, job); }
    if (job.kind !== "close") {
      if (!name) return sheetError("Give it a name first.");
      if (!NEW_NAME.test(name)) return sheetError("Use letters, digits, dashes and underscores, without spaces or dots, starting with a letter or digit.");
      if (job.kind === "rename" && name === job.name) return sheet.close();
    }
    sheetError("");
    go.disabled = true;
    const project = job.kind === "new" && $("sheet-project").checked;      // also ~/Projects/<name>, with Claude Code in it
    const done = await terminalService(job.kind === "new" ? (project ? ["--new", name, "project"] : ["--new", name])
      : job.kind === "rename" ? ["--rename", job.name, name] : ["--close", job.name]);
    // Cancel, Esc or a press outside while it was being done: the sheet is gone, and so nothing follows from the
    // answer. (A new terminal that was already made is simply in the list.) Before, the page still jumped into it.
    const left = sheetJob !== job;
    if (!done.ok) {
      if (left) return;
      go.disabled = false;
      return sheetError(done.text);
    }
    try { await fetch("/api/snapshot?rescan=1", window.lamAsk()); } catch (err) { /* the next refresh shows it */ }
    if (job.kind === "new" && !left) { location.href = terminalUrl(done.text) + "&new=1"; return; }       // straight into it
    if (!left) sheet.close();
    setTimeout(poll, 500);
    setTimeout(poll, 1600);
  });

  // ---------------------------------------------------------------- saved terminals
  // The monitor notes the terminals that are open, with the conversation in each, so they can be brought back
  // later (after a restart of the PC, when tmux has lost them all). Bringing them back and forgetting the ones
  // that are not coming back are done by the terminal service, like starting or closing a terminal: this page
  // only asks, in the Past terminals view, and shows what the monitor reports as saved.

  /** What to do about a terminal saved with something else than what is in it now: nothing, when saving is automatic. */
  function savedOtherHint(s) {
    return s && s.terminals && s.terminals.auto ? "What is here now is saved by itself within a minute." : "Save again to keep this.";
  }
  /** A small bookmark: "this one is saved". Filled when what is saved is what is there now. */
  function savedMark() {
    const m = el("span", "saved-mark");
    m.hidden = true;
    m.appendChild(glyph("bookmark"));
    return m;
  }
  function setSavedMark(m, verdict, s) {
    const kept = s.terminals && s.terminals.saved;
    m.hidden = !verdict || !kept;
    if (m.hidden) return;
    setClass(m, "saved-mark " + verdict);
    const title = "Saved " + whenIn(kept.ts) + (verdict === "yes" ? ". After a restart it waits under Past terminals."
      : verdict === "other" ? ", but with something else than what is here now. " + savedOtherHint(s)
        : verdict === "shell" ? ", as a terminal only. Restore brings the terminal back, not the agent running in it."
          : ". The conversation saved with it is not running here now.");
    if (m.title !== title) { m.title = title; m.setAttribute("aria-label", title); }
  }

  // "save" | "restore" while one runs; the last answer as [it worked, what was said, asked from "settings"]
  let keepBusy = "", keepAsk = false, keepSaid = null, keepTimer = 0, loginBusy = false;
  /** Terminals that are open, but without the conversation that was saved with them (Claude closed, or not up yet). */
  function savedButStopped(s) {
    return ((s && s.terminals && s.terminals.sessions) || []).filter((x) => x.saved === "stopped").map((x) => x.name);
  }
  function renderKeep(s, canManage) {
    const kept = (s.terminals && s.terminals.saved) || null;
    const running = ((s.terminals && s.terminals.sessions) || []).length;
    const gone = kept ? kept.gone : [];
    const stopped = kept ? savedButStopped(s) : [];
    $("keep").hidden = !canManage;
    const few = (names) => names.slice(0, 6).join(", ") + (names.length > 6 ? " and " + (names.length - 6) + " more" : "");
    // Automatic: the monitor keeps the list in step with the open terminals, and never drops one merely because
    // it is gone. The button is then what takes the ones that are not coming back off the list.
    const auto = !!(s.terminals && s.terminals.auto), loose = gone.length + stopped.length;
    setText($("keep-note"), !kept ? (auto ? "The terminals that are open are saved by themselves, with the conversation in each. After a restart of the PC, one press brings them all back."
      : "Save the terminals that are open now, with the conversation in each. After a restart of the PC, one press brings them all back.")
      : (auto ? "Saved automatically. Last change " : "Saved ") + whenIn(kept.ts) + ": " + few(kept.names) + "."
        + (gone.length ? " Not running now: " + few(gone) + "." : "")
        + (stopped.length ? " Open, but without the conversation saved with it: " + few(stopped) + "." : "")
        + (!loose ? " All of them are running." : " Pick single ones in the lists above."));
    setText($("keep-save-word"), auto ? (keepAsk ? "Forget them" : "Forget what is not running")
      : keepAsk ? "Save anyway" : kept ? "Save again" : "Save current terminals");
    $("keep-save").disabled = !!keepBusy || !!pastBusy || !running || (auto && !loose);
    $("keep-save").title = !running ? "No terminals are running" : auto && !kept ? "Nothing is saved yet"
      : auto && !loose ? "Everything that is saved is running: nothing to forget" : "";
    const atLogin = s.terminals ? s.terminals.at_login : null;        // null: this PC has no unit for it
    $("keep-login-row").hidden = atLogin == null;
    if (!loginBusy) $("keep-login").checked = !!atLogin;
    $("keep-login").disabled = loginBusy;
    $("keep-restore").disabled = !!keepBusy || !!pastBusy || !gone.length;
    $("keep-restore").title = !kept ? "Nothing is saved yet" : gone.length ? ""
      : stopped.length ? "Every saved terminal is open. Where its conversation is not running, close that terminal first: Restore then brings it back with the conversation."
        : "Every saved terminal is already running";
    const said = $("keep-said");
    said.hidden = !keepSaid;
    if (keepSaid) { setText(said, keepSaid[1]); setClass(said, "keep-said" + (keepSaid[0] ? "" : " bad")); }
  }
  async function keepDo(what, from) {
    if (keepBusy || pastBusy) return;
    keepBusy = what;
    keepAsk = false;
    clearTimeout(keepTimer);
    keepSaid = [true, what === "save" ? "Saving…" : "Starting the saved terminals…", from];
    if (snap) render();
    const done = await terminalService(["--" + what], 20000);
    try { await fetch("/api/snapshot?rescan=1", window.lamAsk()); } catch (e) { /* the next refresh shows it */ }
    keepSaid = [done.ok, done.ok ? done.text.replace(/\.?$/, ".") : done.text, from];
    if (snap) render();                         // the answer shows at once...
    // ...but the buttons stay off until the page has seen what was done. Until then it still lists the terminals
    // as not running, and a second press of Restore would be told, wrongly, that nothing could be started.
    const pause = (ms) => new Promise((go) => setTimeout(go, ms));
    await pause(700);
    await poll();
    await pause(1300);
    await poll();
    keepBusy = "";
    if (snap) render();
    setTimeout(poll, 4000);                     // a conversation takes a few seconds to come up in its terminal
  }
  $("keep-save").addEventListener("click", () => {
    const kept = snap && snap.terminals && snap.terminals.saved;
    const stopped = kept ? savedButStopped(snap) : [];
    if (kept && (kept.gone.length || stopped.length) && !keepAsk) {         // saving now would let go of something: say what
      keepAsk = true;
      const auto = !!snap.terminals.auto;
      keepSaid = [false, (auto ? "This makes the saved list exactly the terminals as they are right now."
        : "Saving replaces what is saved with the terminals as they are right now.")
        + (kept.gone.length ? " These saved ones are not running and would be forgotten: " + kept.gone.join(", ") + ". Restore them first to keep them." : "")
        + (stopped.length ? " These are open without the conversation saved with them, and would be saved as empty terminals: " + stopped.join(", ") + "." : "")
        + (auto ? " Or press Forget them." : " Or press Save anyway."), "settings"];
      return render();
    }
    keepDo("save", "settings");
  });
  $("keep-login").addEventListener("change", async (e) => {
    const on = e.target.checked;
    loginBusy = true;
    e.target.disabled = true;
    const done = await terminalService(["--at-login", on ? "on" : "off"]);
    try { await fetch("/api/snapshot?rescan=1", window.lamAsk()); } catch (err) { /* the next refresh shows it */ }
    keepSaid = done.ok ? null : [false, done.text, "settings"];
    // The box keeps what was chosen until the monitor reports it (or, if it never does, for a few seconds).
    for (let i = 0; done.ok && i < 6 && !(snap && snap.terminals.at_login === on); i++) {
      await new Promise((go) => setTimeout(go, 500));
      await poll();
    }
    loginBusy = false;
    if (snap) render();
  });
  $("keep-restore").addEventListener("click", () => keepDo("restore", "settings"));

  // ---------------------------------------------------------------- past terminals
  // Terminals that are not running and can come back one at a time, each with its conversation: those lost at
  // a restart (still on the saved list) and those you closed. They have a view of their own. Bringing one back and
  // taking one off its list go to the terminal service, like everything else done to terminals; this page only asks.

  let pastBusy = null;            // { what: "all" | "restore" | "forget", key } while one runs
  let pastSaid = null, pastTimer = 0;      // the last answer, [it worked, what was said], shown for a while
  const pastHide = new Map();     // rows just restored or removed -> since when: hidden until the monitor agrees
  const pastKey = (x) => x.group + ":" + x.name;

  /** The past terminals to list: all the monitor reports, less the ones just restored or removed from here. */
  function pastShown(s) {
    const all = (s.terminals && s.terminals.past) || [];
    const listed = new Set(all.map(pastKey));
    for (const [key, since] of pastHide) if (!listed.has(key) || Date.now() - since > 30000) pastHide.delete(key);
    return all.filter((x) => !pastHide.has(pastKey(x)));
  }
  function renderPast(s, canManage) {
    const past = canManage ? pastShown(s) : [];
    const lost = past.filter((x) => x.group === "lost"), shut = past.filter((x) => x.group === "closed");
    setText($("past-line"), !canManage ? "This device may not start or bring back terminals"
      : [lost.length ? lost.length + " lost at a restart" : "", shut.length ? shut.length + " closed" : ""].filter(Boolean).join(" · ")
        || "Nothing is waiting to come back");
    $("past-lost").hidden = !lost.length;
    $("past-closed").hidden = !shut.length;
    $("past-empty").hidden = !canManage || past.length > 0;
    $("past-note").hidden = !past.length;
    const quiet = !!pastBusy || !!keepBusy;
    if ($("past-all").disabled !== quiet) $("past-all").disabled = quiet;
    setText($("past-all-word"), pastBusy && pastBusy.what === "all" ? "Restoring…" : "Restore all");

    const said = $("past-said");
    said.hidden = !pastSaid;
    if (pastSaid) { setText(said, pastSaid[1]); setClass(said, "keep-said" + (pastSaid[0] ? "" : " bad")); }
    const fill = (list, items) => sync(list, items, pastKey, () => {
      const row = el("div", "past-row");
      const text = el("div", "past-text");
      const top = el("div", "past-top");
      row._name = el("span", "past-name");
      row._when = el("span", "past-when");
      top.append(row._name, row._when);
      row._title = el("div", "past-title");
      row._as = el("span", "past-as");                  // the name it comes back under, when its own is taken
      row._what = el("span");
      row._title.append(row._as, row._what);
      text.append(top, row._title);
      const acts = el("div", "past-actions");
      row._go = el("button", "btn small tone past-go");
      row._go.type = "button";
      row._goWord = el("span", "past-word", "Restore");
      row._go.append(glyph("restore"), row._goWord);
      row._go.addEventListener("click", () => pastDo("restore", row._item));
      row._drop = el("button", "btn small sym past-drop");
      row._drop.type = "button";
      row._drop.appendChild(glyph("x"));
      row._drop.addEventListener("click", () => pastDo("forget", row._item));
      acts.append(row._go, row._drop);
      row.append(text, acts);
      return row;
    }, (row, x) => {
      row._item = x;
      const mine = pastBusy && pastBusy.key === pastKey(x);
      setClass(row, "past-row" + (mine ? " busy" : ""));
      setText(row._name, x.name);
      setText(row._when, x.active ? dur(s.ts - x.active) + " ago" : "");
      const last = x.active ? "Last active " + whenIn(x.active) : "";
      if (row._when.title !== last) row._when.title = last;
      const what = x.title || (x.talk ? "Claude conversation" : "Empty terminal, in your home folder");
      setText(row._what, what);
      setText(row._as, x.taken ? "as " + x.name + "-2" : "");
      const about = (x.taken ? "A terminal called " + x.name + " is open, so this one comes back as " + x.name + "-2. " : "") + what;
      if (row._title.title !== about) row._title.title = about;
      if (row._go.disabled !== quiet) row._go.disabled = row._drop.disabled = quiet;
      setText(row._goWord, mine && pastBusy.what === "restore" ? "Restoring…" : "Restore");
      const go = "Bring back " + x.name + (x.talk ? ", with its conversation" : "");
      if (row._go.title !== go) { row._go.title = go; row._go.setAttribute("aria-label", go); }
      const drop = mine && pastBusy.what === "forget" ? "Removing " + x.name + "…" : "Remove " + x.name + " from this list";
      if (row._drop.title !== drop) { row._drop.title = drop; row._drop.setAttribute("aria-label", drop); }
    });
    fill($("past-lost-list"), lost);
    fill($("past-closed-list"), shut);
  }
  async function pastDo(what, x) {
    if (pastBusy || keepBusy) return;
    pastBusy = { what, key: x ? pastKey(x) : "" };
    clearTimeout(pastTimer);
    pastSaid = null;
    if (snap) render();
    const done = await terminalService(what === "all" ? ["--restore"] : [what === "forget" ? "--forget" : "--restore", x.name, x.group],
      what === "forget" ? 8000 : 20000);
    if (done.ok && x) pastHide.set(pastKey(x), Date.now());       // gone from the list at once, not at the next look
    try { await fetch("/api/snapshot?rescan=1", window.lamAsk()); } catch (e) { /* the next refresh shows it */ }
    pastSaid = [done.ok, done.ok ? done.text.replace(/\.?$/, ".") : done.text];
    if (snap) render();
    // The buttons stay off until the page has seen what was done (as for Restore in Settings).
    const pause = (ms) => new Promise((go) => setTimeout(go, ms));
    await pause(700);
    await poll();
    if (what !== "forget") { await pause(1300); await poll(); }
    pastBusy = null;
    pastTimer = setTimeout(() => { pastSaid = null; if (snap) render(); }, 15000);       // then the answer leaves
    if (snap) render();
    if (what !== "forget") setTimeout(poll, 4000);             // a conversation takes a few seconds to come up
  }
  $("past-all").addEventListener("click", () => pastDo("all", null));

  function renderPastView(s) {
    const { canManage } = terminalRights(s);
    renderPast(s, canManage);
    renderKeep(s, canManage);
  }

  // ---------------------------------------------------------------- leftovers

  function renderLeftovers(s) {
    const list = s.leftovers || [];
    $("leftovers-empty").hidden = list.length > 0;
    $("leftovers-card").classList.toggle("is-empty", list.length === 0);
    setText($("leftovers-note"), list.length ? "The Agents Manager never stops anything itself: copy the command and run it in a terminal" : "");
    sync($("leftovers"), list, (l) => l.id, () => {
      const row = el("div", "leftover");
      row._slot = el("span", "icon-slot");
      const body = el("div");
      row._what = el("div", "what");
      row._from = el("div", "facts");
      row._use = el("div", "facts");
      body.append(row._what, row._from, row._use);
      row._cmd = commandBox("");
      row.append(row._slot, body, row._cmd);
      return row;
    }, (row, l) => {
      setIcon(row._slot, l.level);
      setText(row._what, l.what + (l.n_procs > 1 ? " (" + l.n_procs + " processes)" : ""));
      const origin = l.from || "an agent session";
      setText(row._from, l.kind === "orphan"
        ? "Started by " + origin + (l.from_ended ? ", which ended " + longDur(s.ts - l.from_ended) + " ago." : ", which has ended.")
        : l.kind === "detached" ? "Started by " + origin + ", which has been idle for a long time."
          : "Looks like something an agent left running. It is not certain which one.");
      const use = ["Running for " + longDur(l.age_s)];
      if (l.cpu_avg_cores >= 0.05) use.push("about " + cores(l.cpu_avg_cores));
      use.push(bytes(l.mem_b) + " of memory");
      if (l.vram_b > MB) use.push(bytes(l.vram_b) + " of graphics memory");
      if (l.ports.length) use.push("listening on port " + l.ports.join(", "));
      setText(row._use, use.join(" · "));
      setText(row._cmd._code, l.cmd);
    });
  }

  // ---------------------------------------------------------------- bar lists

  function barList(host, items, opts) {
    const max = Math.max(opts.max || 0, ...items.map(opts.value), 1e-9);
    sync(host, items, opts.key, () => {
      const row = el("div", "bar");
      row._name = el("span", "name");
      row._val = el("span", "val");
      row._track = el("div", "track");
      row._fill = el("i");
      row._track.appendChild(row._fill);
      row.append(row._name, row._val, row._track);
      return row;
    }, (row, it) => {
      const sub = opts.sub ? opts.sub(it) : "";
      const sig = opts.name(it) + "|" + sub;
      if (row._sig !== sig) {
        row._sig = sig;
        row._name.replaceChildren(document.createTextNode(opts.name(it)), ...(sub ? [el("span", "muted", sub)] : []));
      }
      setText(row._val, opts.text(it));
      setWidth(row._fill, (100 * opts.value(it)) / max);
      const lv = opts.level ? opts.level(it) : "";
      setClass(row._track, "track" + (lv ? " lv-" + lv : ""));
      row.title = opts.title ? opts.title(it) : opts.name(it) + ": " + opts.text(it);
    });
  }

  function renderDetails(s) {
    const many = (p) => (p.n > 1 ? "×" + p.n : "");
    barList($("top-cpu"), s.top.cpu.filter((p) => p.cpu_cores >= 0.05).slice(0, 6), {
      key: (p) => p.name, name: (p) => p.name, sub: many, value: (p) => p.cpu_cores, text: (p) => cores(p.cpu_cores),
      title: (p) => p.name + ": " + p.n + (p.n > 1 ? " processes" : " process") + ", " + cores(p.cpu_cores) + ", " + bytes(p.mem_b),
    });
    barList($("top-mem"), s.top.mem.slice(0, 6), {
      key: (p) => p.name, name: (p) => p.name, sub: many, value: (p) => p.mem_b, text: (p) => bytes(p.mem_b),
      title: (p) => p.name + ": " + p.n + (p.n > 1 ? " processes" : " process") + ", " + bytes(p.mem_b),
    });
    barList($("temps"), s.temps, {
      key: (t) => t.id, name: (t) => t.label, value: (t) => t.c, text: (t) => Math.round(t.c) + " °C",
      max: Math.max(100, ...s.temps.map((t) => t.crit_c || 0)),
      level: (t) => (t.crit_c && t.c >= t.crit_c ? "crit" : t.warn_c && t.c >= t.warn_c ? "warn" : ""),
      title: (t) => t.label + ": " + t.c + " °C" + (t.warn_c ? " (warning from " + t.warn_c + " °C)" : ""),
    });
    sync($("fans"), s.fans, (f) => f.id, () => el("span", "chip"), (c, f) => setText(c, f.label + " " + f.rpm + " rpm"));

    const fo = s.folders || { items: [] };
    setText($("folders-note"), fo.scanning ? "measuring now…" : fo.age_s == null ? "first measurement starts shortly"
      : "measured " + dur(fo.age_s) + " ago");
    barList($("folders"), fo.items, {
      key: (f) => f.path, name: (f) => f.path, value: (f) => f.b,
      sub: (f) => (f.change_b && Math.abs(f.change_b) >= 0.1 * GB ? signedBytes(f.change_b) + " in " + dur(f.over_s) : "")
        + (f.main ? "" : " (not on the main disk)"),
      text: (f) => (f.partial ? "at least " : "") + bytes(f.b),
    });
    const sc = s.scratch || [];
    $("scratch-head").hidden = sc.length === 0;
    barList($("scratch"), sc, {
      key: (x) => x.label, name: (x) => x.label, sub: (x) => (x.live ? "" : "session ended"), value: (x) => x.b,
      text: (x) => (x.partial ? "at least " : "") + bytes(x.b),
    });
    const cr = (s.crash && s.crash.items) || [];
    $("crash-head").hidden = cr.length === 0;
    sync($("crash"), cr.slice(0, 6), (c) => c.program + ":" + c.ts, () => el("li"), (li, c) => {
      setText(li, c.program + " · " + when(c.ts) + (c.core ? " · left a " + bytes(c.b) + " crash dump" : ""));
    });
  }

  // ---------------------------------------------------------------- events

  let seenBefore = 0;
  try { seenBefore = Number(localStorage.getItem("lam-seen")) || 0; } catch (e) { /* private mode */ }
  function renderEvents(s) {
    const ev = s.events || [];
    $("events-empty").hidden = ev.length > 0;
    sync($("events"), ev.slice(0, 14), (e) => e.id + ":" + e.ts, () => {
      const li = el("li", "event");
      li._slot = el("span", "icon-slot");
      const body = el("div");
      li._msg = el("p");
      const meta = el("div", "when");
      li._when = el("span");
      li._new = el("span", "new-badge", "New");
      li._new.title = "New since you last looked";
      meta.append(li._when, li._new);
      body.append(li._msg, meta);
      li.append(li._slot, body);
      return li;
    }, (li, e) => {
      setIcon(li._slot, e.level === "crit" || e.level === "warn" ? e.level : "info");
      setText(li._msg, e.msg);
      let w = when(e.ts);
      if (e.end == null) w += " · still going";
      else if (e.end - e.ts >= 120) w += " · lasted " + longDur(e.end - e.ts);
      setText(li._when, w);
      li._new.hidden = !(seenBefore && e.ts > seenBefore);
    });
  }

  // ---------------------------------------------------------------- the full update of the PC
  // updater/update-pc.sh updates everything and cleans up. The button asks the terminal service to start it
  // (attach.sh --update), like starting a terminal; what it is doing comes with every snapshot (s.update), and
  // its log is read from /api/update only while the Log fold is open.

  const UPDATE_PILL = { running: ["working", "Updating"], ok: ["ok", "Updated"], warn: ["warn", "Updated, with notes"],
    fail: ["fail", "Some steps failed"], interrupted: ["warn", "Stopped"], never: ["idle", "Not run yet"] };
  const LOG_LINES = 2000;
  let updateMine = false;            // started from this page: the log opens by itself
  let logRun = "", logNext = 0, logText = "", logBusy = false;

  function renderUpdate(s) {
    const u = s.update, card = $("update-card");
    card.hidden = !u;
    $("update-empty").hidden = !!u;
    if (!u) return setText($("update-note"), "");
    const may = terminalRights(s);
    const running = u.state === "running";
    const key = running ? "running" : u.state === "done" ? (u.result || "ok") : u.state;
    const [pill, word] = UPDATE_PILL[key] || UPDATE_PILL.never;
    // The status: a pill, then the few facts that matter.
    const facts = [];
    if (running) facts.push("Step " + u.i + " of " + u.n + (u.step ? " · " + u.step : ""));
    else if (u.state === "never") facts.push("System, snaps, Claude Code, Codex, hf and more, then a clean-up");
    else {
      const ago = s.ts - (u.ended || u.started);
      facts.push(ago < 120 ? "just now" : longDur(ago) + " ago");
      if (u.state === "done" && u.ended > u.started) facts.push("took " + dur(u.ended - u.started));
      if (u.freed_b >= MB) facts.push(bytes(u.freed_b) + " freed");
    }
    const sig = [key, facts.join("|"), u.restart, u.restart_why].join("#");
    const line = $("update-line");
    if (line._sig !== sig) {
      line._sig = sig;
      const parts = [statePill(pill, word), el("span", "upd-text", facts.join(" · "))];
      if (u.restart) {
        const c = chip("warn", "Restart needed");
        c.title = u.restart_why ? "Restart the PC when you can: " + u.restart_why : "Restart the PC when you can";
        parts.push(c);
      }
      line.replaceChildren(...parts);
    }
    setText($("update-note"), running ? "Started " + clock(u.started) : "Everything on this PC, then a clean-up");
    $("update-meter").hidden = !running;
    if (running) setWidth($("update-fill"), u.n ? (100 * u.done_n) / u.n : 0);
    // What needs you: the steps with a problem or a note, and why a restart is wanted.
    const setupShown = u.setup !== "ok" && !running && may.canManage;
    // (what the setup box below already says is left out)
    const items = (running ? [] : u.attention || []).filter((x) => !(setupShown && x.note.includes("install-updater.sh")));
    if (u.restart && !running && !items.some((x) => x.name === "Restart")) {
      items.unshift({ name: "Restart", state: "note", note: "when you can" + (u.restart_why ? ", for: " + u.restart_why : "") });
    }
    const list = $("update-list");
    list.hidden = !items.length;
    sync(list, items, (x) => x.name + "|" + x.state + "|" + x.note, (x) => {
      const li = el("li");
      const body = el("div");
      body.append(el("b", null, x.name), el("span", null, " " + x.note));
      li.append(icon(x.state === "fail" ? "crit" : x.state === "warn" ? "warn" : "info"), body);
      return li;
    }, () => {});
    // The one-time setup that lets it update system packages and snaps without a password.
    const setup = $("update-setup");
    setup.hidden = !setupShown;
    if (!setup.hidden) {
      setText($("update-setup-text"), u.setup === "outdated"
        ? "The part of the update that runs as root has changed. Run this once more, in a terminal on this PC:"
        : "One-time setup, so the update can also install system packages and snaps. Run this in a terminal on this PC (it asks for your password):");
      if (!setup._box || setup._box._code.textContent !== u.setup_cmd) {
        if (setup._box) setup._box.remove();
        setup._box = commandBox(u.setup_cmd);
        setup.appendChild(setup._box);
      }
    }
    const go = $("update-go");
    go.hidden = !may.canManage;
    go.disabled = running;
    setText($("update-go-word"), running ? "Updating…" : "Update PC");
    // The log: for whoever may watch a terminal, once there is a run to show.
    const box = $("update-log-box");
    box.hidden = !u.run || !may.canWatch;
    if (updateMine && running && !box.hidden && !box.open) { box.open = true; updateMine = false; }
    if (box.open && !box.hidden && (u.run !== logRun || u.log_b > logNext)) fetchLog();
  }

  async function fetchLog() {
    const u = snap && snap.update;
    if (logBusy || !u || !u.run || !$("update-log-box").open) return;
    logBusy = true;
    const pre = $("update-log");
    try {
      for (let k = 0; k < 8; k++) {                       // a long log comes in a few pieces
        const fresh = logRun !== u.run;
        const r = await fetch("/api/update?run=" + encodeURIComponent(u.run) + (fresh ? "" : "&after=" + logNext), { cache: "no-store" });
        if (!r.ok) break;
        const d = await r.json();
        const atEnd = fresh || pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 24;
        if (fresh || d.reset) logText = "";
        logRun = d.run;
        logNext = d.next;
        if (d.text) {
          logText += d.text;
          const lines = logText.split("\n");
          if (lines.length > LOG_LINES + 1) logText = lines.slice(-LOG_LINES - 1).join("\n");
        }
        if (fresh || d.reset || d.text) {
          setText(pre, logText.replace(/^\n+/, "") || "Nothing printed yet.");
          if (atEnd) pre.scrollTop = pre.scrollHeight;
        }
        if (!d.text || d.next >= d.size) break;
      }
    } catch (e) { /* the next snapshot tries again */ } finally { logBusy = false; }
  }
  $("update-log-box").addEventListener("toggle", () => { if ($("update-log-box").open) fetchLog(); });
  $("update-go").addEventListener("click", () => sheetShow({ kind: "update" }));

  /** Ask the terminal service to start the update. Its answer can be lost on the way on a busy PC even though the
   *  update did start, so before saying it failed, look for a new run in the next snapshots. */
  async function startUpdate(go, job) {
    const before = snap && snap.update ? snap.update.run : "";
    const done = await terminalService(["--update"], 10000);
    let started = done.ok;
    const pause = (ms) => new Promise((ok) => setTimeout(ok, ms));
    for (let i = 0; !started && i < 5 && !/^(An update|The update|Unknown)/.test(done.text); i++) {
      await pause(1000);
      try { await fetch("/api/snapshot?rescan=1", window.lamAsk()); } catch (e) { /* the next try */ }
      await poll();
      const u = snap && snap.update;
      started = !!u && u.state === "running" && u.run !== before;
    }
    const left = sheetJob !== job;          // the sheet was closed meanwhile: say nothing into whatever is open now
    if (!started) {
      if (left) return;
      go.disabled = false;
      return sheetError(done.text);
    }
    if (!left) sheet.close();
    updateMine = true;
    try { await fetch("/api/snapshot?rescan=1", window.lamAsk()); } catch (e) { /* the next refresh shows it */ }
    setTimeout(poll, 600);
    setTimeout(poll, 1800);
  }

  // ---------------------------------------------------------------- views
  // One view at a time beside the menu. The address keeps it (#cloud, #pc, ...), so a reload and the Back button
  // work; with no view in the address the app opens on Agents. Only the view on screen is redrawn at a refresh.

  const VIEWS = ["agents", "cloud", "past", "pc", "updates"];
  const VIEW_OF = {};                         // the id of anything inside a view -> that view
  for (const v of VIEWS) for (const node of $("view-" + v).querySelectorAll("[id]")) VIEW_OF[node.id] = v;
  const viewTabs = Array.from(document.querySelectorAll(".nav[data-view], .tabbar [data-view]"));
  let view = "agents";
  function viewInAddress() {
    const v = location.hash.slice(1);
    return VIEWS.includes(v) ? v : "agents";
  }
  function showView(v, keepScroll) {
    if (view === "past" && v !== "past" && !keepBusy) { keepAsk = false; keepSaid = null; }      // left: the question and the last answer are done with
    view = v;
    for (const name of VIEWS) $("view-" + name).hidden = name !== v;
    for (const a of viewTabs) {
      const on = a.dataset.view === v;
      a.classList.toggle("on", on);
      if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    }
    if (!keepScroll) scrollTo(0, 0);
    if (snap) {
      render();
      if (v === "pc") loadHistory();
    }
  }
  addEventListener("hashchange", () => showView(viewInAddress()));

  // ---------------------------------------------------------------- the menu, and This PC always in sight

  const PC_WORD = { ok: "All well", warn: "Needs attention", crit: "Critical" };
  /** One of the four small meters: its number, its bar, the bar's colour when an alert is about it. */
  function smallMeter(id, pct, level, title) {
    const known = pct != null;
    setText($(id), known ? Math.round(pct) + "%" : "–");
    setWidth($(id + "-fill"), known ? pct : 0);
    setClass($(id + "-fill").parentNode, "meter" + (level !== "ok" ? " lv-" + level : ""));
    setTitle($(id + "-row"), title);
  }
  /** The update, in a few words: for the line that leads to the Updates view. */
  function updateShort(u, s) {
    const running = u.state === "running";
    const key = running ? "running" : u.state === "done" ? (u.result || "ok") : u.state;
    const word = (UPDATE_PILL[key] || UPDATE_PILL.never)[1];
    if (running) return word + " · step " + u.i + " of " + u.n;
    if (u.state === "never") return "Updates · not run yet";
    const ago = s.ts - (u.ended || u.started);
    return word + " · " + (ago < 120 ? "just now" : longDur(ago) + " ago") + (u.restart ? " · restart needed" : "");
  }
  function renderSide(s) {
    const alerts = s.health.alerts, n = s.agent_counts, may = terminalRights(s);
    // the views and their counts
    setText($("n-agents"), n.total || "");
    $("n-agents").classList.toggle("hot", n.waiting > 0);
    setTitle($("n-agents"), n.waiting ? n.waiting + " waiting for you" : "");
    const badge = $("tab-badge");
    setText(badge, n.waiting || "");
    badge.hidden = !n.waiting;
    setAttr(badge.parentNode, "aria-label", n.waiting ? "Agents, " + n.waiting + " waiting for you" : "Agents");
    const clouds = s.cloud || [];
    $("nav-cloud").hidden = $("tab-cloud").hidden = clouds.length === 0;      // no cloud sessions: nothing to go and see
    setText($("n-cloud"), clouds.filter((x) => !CLOUD_DONE.has(x.state)).length || "");
    const past = pastShown(s).length;
    $("nav-past").hidden = !may.canManage;              // bringing a terminal back is for whoever may start one
    setText($("n-past"), past || "");
    $("past-link").hidden = !may.canManage;
    setText($("past-link-word"), past ? "Past terminals (" + past + ")" : "Past terminals");
    const u = s.update;
    $("nav-updates").hidden = $("pc-update").hidden = !u;
    if (u) {
      setText($("n-updates"), u.state === "running" ? "running" : u.restart ? "restart" : "");
      setText($("pc-update-word"), updateShort(u, s));
    }
    $("term-new").hidden = $("tab-new").hidden = !may.canManage;       // whoever may type may also start, rename and close

    // This PC: the verdict, and the four numbers worth a glance
    const lv = s.health.level;
    setClass($("pc-pill"), "state st-" + (lv === "ok" ? "ok" : lv === "warn" ? "warn" : "fail"));
    setText($("pc-word"), PC_WORD[lv] || "No data");
    setTitle($("side-pc"), s.health.headline);
    for (const dot of [$("pc-dot"), $("tab-pc-dot")]) {
      dot.hidden = lv === "ok";
      dot.classList.toggle("crit", lv === "crit");
    }
    const c = s.cpu, m = s.mem, g = s.gpu;
    const disk = s.disks.find((d) => d.mount === "/") || s.disks.find((d) => !d.is_ram) || null;
    const diskLevel = disk ? worst(alerts, (a) => a.section === "disks" && a.id.endsWith(":" + disk.mount)) : "ok";
    for (const p of ["pc", "m"]) {
      smallMeter(p + "-cpu", c.busy_pct, worst(alerts, ALERT_OF.cpu), "Processor: how busy it is");
      smallMeter(p + "-mem", m.total_b ? (100 * m.used_b) / m.total_b : null, worst(alerts, ALERT_OF.mem),
        "Memory: " + bytes(m.used_b) + " of " + bytes(m.total_b) + " in use");
      $(p + "-gpu-row").hidden = !g.ok;
      if (g.ok) smallMeter(p + "-gpu", g.util_pct, worst(alerts, ALERT_OF.gpu), "Graphics card: how busy it is");
      $(p + "-disk-row").hidden = !disk;
      if (disk) smallMeter(p + "-disk", disk.used_pct, diskLevel, disk.label + ": " + bytes(disk.avail_b) + " free of " + bytes(disk.total_b));
    }
  }

  function renderFooter(s) {
    const me = s.self;
    const bad = Object.entries(me.sources || {}).filter(([, v]) => v !== "ok" && v !== "none running");
    const problems = (bad.length ? " Not available: " + bad.map(([k, v]) => k + " (" + v + ")").join(", ") + "." : "")
      + (me.config_error ? " Settings file: " + me.config_error + "." : "")
      + (broken.size ? " Could not be drawn just now: " + Array.from(broken).join(", ") + ". Reloading the page may help." : "");
    const host = s.host + " · up " + longDur(s.uptime_s);
    setText($("foot-short"), host + " · Agents Manager " + me.version + "." + problems);
    setText($("foot-long"), host + " · Agents Manager " + me.version + " is using " + bytes(me.rss_b) + " of memory and "
      + me.cpu_pct.toFixed(1) + "% of one processor thread. It refreshes every " + s.interval_s + " s while this page is open"
      + (me.throttled ? " (slowed down to stay light)" : "") + ". The Agents Manager itself only reads; typing happens in your tmux sessions."
      + problems);
    setTitle($("brand"), host);
    if (view === "pc") setText($("pc-line"), s.health.headline + " · " + host);
    setText($("settings-about"), "Agents Manager " + me.version + " on " + s.host + ".");
  }

  // ---------------------------------------------------------------- polling

  let snap = null, hist = null, range = "1h", lastOk = 0, pollTimer = null, histTimer = null, busy = false;

  // Each part of the page is drawn on its own: one that fails (a value it did not expect) leaves the others
  // standing, and the foot of the page says so. A part that belongs to a view is drawn only while that view is
  // the one on screen; the rest (what needs attention, the menu, This PC, an open sheet) always.
  const PARTS = [["what needs attention", renderAlerts, ""], ["the menu", renderSide, ""], ["Agents", renderAgents, "agents"],
    ["Cloud", renderCloud, "cloud"], ["Past terminals", renderPastView, "past"], ["the tiles", renderTiles, "pc"],
    ["Disks", renderDisks, "pc"], ["Leftovers", renderLeftovers, "pc"], ["the details", renderDetails, "pc"],
    ["Events", renderEvents, "pc"], ["Updates", renderUpdate, "updates"], ["the open sheet", sheetFollow, ""],
    ["the foot line", renderFooter, ""]];
  const broken = new Set();
  function render() {
    if (!snap) return;
    for (const [name, draw, where] of PARTS) {
      if (where && where !== view) continue;
      try {
        draw(snap);
        broken.delete(name);
      } catch (e) {
        if (!broken.has(name) && window.console) console.error("The Agents Manager could not draw " + name, e);
        broken.add(name);
      }
    }
  }

  async function poll() {
    if (busy) return;
    busy = true;
    try {
      const r = await fetch("/api/snapshot", window.lamAsk());
      if (r.status === 401) { location.reload(); return; }
      // The app was updated while this page was open (fresh.js): load it again, but not under someone's
      // hands. With a sheet open or a field in use it waits; the next answer asks again.
      if (window.lamOld(r) && !document.querySelector("dialog[open]") && !/^(INPUT|TEXTAREA|SELECT)$/.test((document.activeElement || document.body).tagName)) {
        location.reload();
        return;
      }
      if (r.ok) {
        const first = !snap;
        snap = await r.json();
        lastOk = Date.now();
        render();
        if (first) {
          document.body.classList.replace("loading", "ready");        // the view rises in, once
          setTimeout(() => document.body.classList.remove("ready"), 1500);
          settled = true;
          if (view === "pc") loadHistory();
        }
      }
    } catch (e) { /* the freshness check below reports it */ } finally { busy = false; }
    freshness();
  }

  /** The trend lines of the tiles: asked for only while This PC is the view on screen. */
  async function loadHistory() {
    if (view !== "pc") return;
    const want = range;
    for (const t of Object.values(TILES)) t.spark.root.classList.toggle("loading", !hist || hist.range !== want);
    try {
      const r = await fetch("/api/history?range=" + want, { cache: "no-store" });
      if (r.ok && want === range) {
        hist = await r.json();
        if (snap) renderSparks(hist, snap);
      }
    } catch (e) { /* keep the previous trend on screen */ }
    for (const t of Object.values(TILES)) t.spark.root.classList.remove("loading");
  }

  /** A tab in the background: one quiet look (it does not count as someone watching, so the monitor stays
   *  slow), and only the tab's own title and icon follow it. */
  async function peek() {
    if (busy || !document.hidden) return;
    busy = true;
    try {
      const r = await fetch("/api/snapshot?peek=1", window.lamAsk());
      if (r.status === 401 || window.lamOld(r)) { location.reload(); return; }      // updated meanwhile, and nobody is looking
      if (r.ok) {
        renderTab(await r.json());
        lastOk = Date.now();
      }
    } catch (e) { /* the freshness check below reports it */ } finally { busy = false; }
    freshness();
  }

  // Are answers still coming? A steady dot and "Live" while they are (the time of the last one is in its tip);
  // when they stop, the dot goes hollow and the words say for how long.
  const lives = Array.from(document.querySelectorAll(".live"));
  function freshness() {
    const age = lastOk ? (Date.now() - lastOk) / 1000 : 0;
    // In the background the looks are 15 s apart, and browsers slow a hidden tab's timers down to one a minute.
    const stale = lastOk > 0 && age > (document.hidden ? 150 : 10);
    document.body.classList.toggle("stale", stale);
    const word = !lastOk ? "Connecting…" : stale ? "No answer for " + dur(age) : "Live";
    const tip = !lastOk ? word : stale ? "No answer from the Agents Manager for " + dur(age) : "Updated " + clock(lastOk / 1000, true);
    for (const live of lives) {
      live.classList.toggle("off", !lastOk || stale);
      setText(live.lastElementChild, word);
      setTitle(live, tip);
    }
    if (stale) {
      document.title = "? No data · " + APP;
      window.lamIcon(null);
    }
  }

  function start() {
    stop();
    if (document.hidden) {                  // a hidden tab stops asking, so the monitor can slow down...
      pollTimer = setInterval(peek, PEEK_MS);       // ...but its title and icon stay true
      return;
    }
    poll();
    if (snap) loadHistory();
    pollTimer = setInterval(poll, POLL_MS);
    histTimer = setInterval(loadHistory, HISTORY_MS[range]);
  }
  function stop() {
    clearInterval(pollTimer);
    clearInterval(histTimer);
  }

  for (const b of document.querySelectorAll(".ranges button")) {
    b.addEventListener("click", () => {
      range = b.dataset.range;
      const all = Array.from(document.querySelectorAll(".ranges button"));
      for (const o of all) o.setAttribute("aria-pressed", String(o === b));
      b.parentNode.style.setProperty("--i", String(all.indexOf(b)));       // the thumb slides to it
      start();
    });
  }
  // Light follows the mouse across the glass panel under it. Only while the mouse moves; nothing runs at rest.
  if (matchMedia("(hover: hover) and (pointer: fine)").matches && !REDUCED) {
    let lit = null, last = null;
    const place = () => {
      const e = last;
      last = null;
      const panel = glassLook() && e.target instanceof Element ? e.target.closest(".glass") : null;
      if (lit && lit !== panel) lit.classList.remove("lit");
      lit = panel;
      if (!panel) return;
      const r = panel.getBoundingClientRect();
      panel.style.setProperty("--mx", Math.round(e.clientX - r.left) + "px");
      panel.style.setProperty("--my", Math.round(e.clientY - r.top) + "px");
      panel.classList.add("lit");
    };
    document.addEventListener("pointermove", (e) => {
      if (!glassLook() && !lit) return;       // the Simple look has no highlight to move
      if (!last) requestAnimationFrame(place);
      last = e;
    }, { passive: true });
    document.documentElement.addEventListener("pointerleave", () => { if (lit) lit.classList.remove("lit"); lit = null; });
  }
  // Settings: which look this device uses. Switching takes effect at once and is remembered here only.
  const settings = $("settings");
  for (const input of settings.querySelectorAll('input[name="look"]')) {
    input.checked = input.value === (glassLook() ? "glass" : "simple");
    input.addEventListener("change", () => {
      if (!input.checked) return;
      root.dataset.look = input.value;
      try { localStorage.setItem("lam-look", input.value); } catch (e) { /* private mode: lasts until the page is closed */ }
      paintBrowserBar();
    });
  }
  for (const id of ["settings-btn", "m-settings"]) $(id).addEventListener("click", () => { if (!settings.open) settings.showModal(); });
  closesOutside(settings);
  $("tab-new").addEventListener("click", () => sheetShow({ kind: "new" }));
  document.addEventListener("visibilitychange", start);
  setInterval(freshness, 1000);
  loadMe();
  setInterval(loadMe, 60000);
  setTimeout(() => { try { localStorage.setItem("lam-seen", String(Math.floor(Date.now() / 1000))); } catch (e) { /* ignore */ } }, 15000);
  paintBrowserBar();
  showView(viewInAddress(), true);
  start();
})();
