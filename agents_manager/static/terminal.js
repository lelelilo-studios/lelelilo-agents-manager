"use strict";
// One tmux session behind one bar: a tab per session with a mark for its agent's state (nav.js draws them; the
// tab of this session also says the state in words), the two ways of opening it, text size. Reached in one of two ways:
//   /terminal   open: the session itself, through the terminal service (ttyd) that the Agents Manager passes along
//               under /tty. You can type; a phone gets the keys its keyboard lacks.
//   /watch      view only: a copy of the session's screen, read again every second. Nothing is ever sent to
//               the session. For Claude Code, earlier turns of the conversation can be loaded above the
//               screen from the session's own record, because its full-screen display leaves no scrollback.
(() => {
  const $ = (id) => document.getElementById(id);
  const VIEW = location.pathname === "/watch";
  const frame = $("tp-frame");
  const params = new URLSearchParams(location.search);
  const NAME_OK = /^[A-Za-z0-9_.-]{1,64}$/;
  let session = params.get("s") || "";
  let ttyKey = "";            // lets this page load the terminal service's page; read from /api/me
  const JUST_MADE = params.get("new") === "1" ? Date.now() : 0;      // the main page has just created this session
  const KEYS = { esc: "\x1b", tab: "\t", "shift-tab": "\x1b[Z", enter: "\r", "ctrl-c": "\x03", "ctrl-o": "\x0f", "ctrl-b": "\x02",
    pgup: "\x1b[5~", pgdn: "\x1b[6~", "ctrl-end": "\x1b[1;5F" };
  const REPEAT_AFTER_MS = 350, REPEAT_EVERY_MS = 70;          // a held wheel key, arrow or Page key, as on a keyboard
  const WHEEL_TAP = 3;                                        // notches of the mouse wheel for one press of a wheel key
  const ARROWS = { up: "A", down: "B", right: "C", left: "D" };
  const here = (name) => (VIEW ? "/watch" : "/terminal") + "?s=" + encodeURIComponent(name);
  const pad = (n) => String(n).padStart(2, "0");

  document.body.classList.toggle("tp-viewing", VIEW);
  $("tp-viewnote").hidden = !VIEW;
  $("tp-keys-toggle").hidden = VIEW;
  $(VIEW ? "tp-mode-view" : "tp-mode-type").setAttribute("aria-current", "page");       // the switch shows where you are

  /** The switch between the two modes: the other one is a link to the same session, or greyed out with the reason. */
  function showModes(name, me, live) {
    const may = (status) => status === 200 || status === 401;              // 401: the page there asks for the code
    const sides = [
      ["tp-mode-view", "/watch", VIEW, may(me.watch), "View only: watch without typing", "Viewing terminals is not allowed from this device."],
      ["tp-mode-type", "/terminal", !VIEW, may(me.type) && live, "Type: open the session itself",
        may(me.type) ? "The terminal service is not running on the PC." : "Typing is not allowed from this device."]];
    for (const [id, path, current, allowed, title, why] of sides) {
      const a = $(id);
      a.title = current ? title + " (you are here)" : allowed ? title : why;
      if (current || !allowed) a.removeAttribute("href");
      else a.href = path + (name ? "?s=" + encodeURIComponent(name) : "");
      if (!current && !allowed) a.setAttribute("aria-disabled", "true");
      else a.removeAttribute("aria-disabled");
    }
  }

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  }
  function store(key, value) {
    try {
      if (value === undefined) return localStorage.getItem(key);
      localStorage.setItem(key, value);
    } catch (e) { /* private mode: settings just do not stick */ }
    return null;
  }
  /** A message in place of the terminal: optionally a command to run, or the access-code box. */
  function message(text, withCommand, askCode) {
    const box = $("tp-msg");
    box.hidden = !text;
    $("tp-code").hidden = !askCode;
    (VIEW ? $("tp-view") : frame).hidden = !!text;
    box.replaceChildren();
    if (!text) return;
    box.appendChild(el("p", null, text));
    if (withCommand) box.appendChild(el("code", null, withCommand));
  }

  // ---- the terminal inside the frame (same address, so it can be reached directly)
  function term() {
    try { return frame.contentWindow && frame.contentWindow.term; } catch (e) { return null; }
  }
  function send(seq) {
    const t = term();
    if (!t) return;
    if (typeof t.input === "function") t.input(seq, true);
    else if (t._core && t._core.coreService) t._core.coreService.triggerDataEvent(seq, true);
  }
  function sendKey(name, held) {
    if (name === "wheel-up" || name === "wheel-down") return sendWheel(name === "wheel-up", held ? 1 : WHEEL_TAP);
    if (ARROWS[name]) {
      const t = term();
      const app = t && t.modes && t.modes.applicationCursorKeysMode;
      send((app ? "\x1bO" : "\x1b[") + ARROWS[name]);
    } else if (KEYS[name]) send(KEYS[name]);
  }
  /** The mouse wheel, as two keys: what the terminal sends when a wheel is turned over it on a PC, `notches` times.
   *  A program that asked for the mouse (Claude Code's full screen) gets the wheel itself, in the middle of the
   *  screen, and scrolls its own view. To any other program a wheel is the Up or Down arrow, because inside tmux
   *  the terminal has no history of its own to scroll. */
  function sendWheel(up, notches) {
    const t = term();
    if (!t) return;
    const mouse = t.modes && t.modes.mouseTrackingMode;
    if (mouse && mouse !== "none" && mouse !== "x10") {          // (x10: clicks only, no wheel)
      send(("\x1b[<" + (up ? 64 : 65) + ";" + Math.max(1, t.cols >> 1) + ";" + Math.max(1, t.rows >> 1) + "M").repeat(notches));
    } else for (let i = 0; i < notches; i++) sendKey(up ? "up" : "down");
  }

  // ---- a phone's own keyboard comes up when you tap in the terminal, and only then
  // The terminal types through a hidden text field, and that field has the focus from the moment the terminal
  // connects. On Android a tap anywhere on the page brings the keyboard up while a text field has the focus, so
  // every key of the pad opened it. So the field says it wants no on-screen keyboard (inputmode none) until you tap
  // in the terminal, and says so again once the keyboard has been put away. It keeps the focus all the while: a
  // real keyboard goes on typing, and a keyboard that is up stays up while the pad is used. Only where there is a
  // touch screen: a computer without one has no such keyboard, and its terminal is left exactly as it was.
  const TOUCH = navigator.maxTouchPoints > 0 || matchMedia("(pointer: coarse)").matches;
  let wantKeyboard = false;
  function syncKeyboard() {
    const t = term(), field = TOUCH && t && t.textarea;
    if (!field) return;
    const doc = field.ownerDocument;
    if (!doc.lamTaps) {              // once for each terminal page (it is a new one after the frame loads again)
      doc.lamTaps = true;
      // A tap in the terminal (a swipe is not one: it scrolls) asks for the keyboard. This runs before the terminal's
      // own handler, which gives the field the focus; taking the focus away first makes that a fresh focus inside
      // the tap, which is what shows a phone's keyboard.
      doc.addEventListener("mousedown", () => {
        if (wantKeyboard) return;
        wantKeyboard = true;
        const now = term() && term().textarea;
        if (!now) return;
        now.removeAttribute("inputmode");
        if (doc.activeElement === now) now.blur();
      }, true);
    }
    if (wantKeyboard) field.removeAttribute("inputmode");
    else if (field.getAttribute("inputmode") !== "none") field.setAttribute("inputmode", "none");
  }
  // The keyboard was put away: the page is as tall again as it was. (A keyboard takes more than KEYBOARD_PX of the
  // height; the address bar coming and going takes less.)
  const KEYBOARD_PX = 120;
  let seenWidth = 0, tallest = 0, lowered = false;
  function watchKeyboard() {
    const vv = window.visualViewport;
    const w = vv ? vv.width * vv.scale : innerWidth, h = vv ? vv.height * vv.scale : innerHeight;      // (scale: pinching in is not a keyboard)
    if (Math.abs(w - seenWidth) > 8) { seenWidth = w; tallest = h; lowered = false; return; }        // the phone was turned: measure again
    const wasUp = h > tallest + KEYBOARD_PX;         // it was up while the phone was turned, and has gone now
    tallest = Math.max(tallest, h);
    if (h < tallest - KEYBOARD_PX) lowered = true;
    else if (wasUp || (lowered && h > tallest - KEYBOARD_PX / 2)) {
      lowered = false;
      wantKeyboard = false;
      syncKeyboard();
    }
  }

  // ---- text size, remembered per device (one setting for typing, one for viewing)
  let fontSize = Number(store("lam-term-font")) || (Math.min(innerWidth, innerHeight) < 600 ? 12 : 14);
  function applyFont() {
    const t = term();
    if (!t || !t.options) return;
    if (t.options.fontSize !== fontSize) {
      t.options.fontSize = fontSize;
      try {
        if (typeof t.fit === "function") t.fit();                 // use the whole frame at the new size
        frame.contentWindow.dispatchEvent(new Event("resize"));
      } catch (e) { /* refits on the next resize */ }
    }
    paintTerm(t);
    syncKeyboard();
    document.body.dataset.inputApi = typeof t.input === "function" ? "input" : t._core && t._core.coreService ? "core" : "none";
  }
  /** The terminal's background is the page's dark card (the terminal program's own grey would sit on it as a
   *  lighter box). Its other colours are left as they are. Done once per terminal: it is new after a reconnect. */
  const TERM_BG = "#0b0e15";
  function paintTerm(t) {
    const theme = t.options.theme || {};
    if (theme.background === TERM_BG) return;
    try { t.options.theme = Object.assign({}, theme, { background: TERM_BG }); } catch (e) { /* keeps its own colours */ }
  }
  function changeFont(delta) {
    fontSize = Math.max(8, Math.min(24, fontSize + delta));
    store("lam-term-font", String(fontSize));
    applyFont();
  }
  $("tp-smaller").addEventListener("click", () => (VIEW ? changeViewFont(-1) : changeFont(-1)));
  $("tp-bigger").addEventListener("click", () => (VIEW ? changeViewFont(1) : changeFont(1)));
  if (!VIEW) {
    // The bar's own buttons must not take the focus from the terminal either, or a phone closes its keyboard
    // every time the text size is changed or the keys are shown. (They still work from a keyboard.)
    for (const id of ["tp-smaller", "tp-bigger", "tp-keys-toggle"]) $(id).addEventListener("pointerdown", (e) => e.preventDefault());
  }
  // Apply the text size as soon as the terminal exists (asked again each time one is opened, and given up after
  // 20 s: before, this timer ran for good when no terminal could load), then keep checking while the page is in
  // front, because the terminal restores its own size when it reconnects.
  let early = 0;
  function awaitTerm() {
    clearInterval(early);
    const until = Date.now() + 20000;
    early = setInterval(() => {
      if (term()) applyFont();
      if (term() || Date.now() > until) clearInterval(early);
    }, 120);
  }
  if (!VIEW) setInterval(() => { if (!document.hidden) applyFont(); }, 1000);

  // ---- on-screen keys. They must not take focus, or a phone would close its keyboard while you type. (They do not
  //      bring it up either: see syncKeyboard above.)
  const keys = $("tp-keys");
  let keysOn = store("lam-term-keys");
  keysOn = keysOn === null ? matchMedia("(pointer: coarse)").matches : keysOn === "1";
  if (params.get("keys") === "1") keysOn = true;       // e.g. a bookmark for a touch screen that reports a mouse
  function showKeys() {
    keys.hidden = !keysOn;
    $("tp-keys-toggle").setAttribute("aria-pressed", String(keysOn));
    $("tp-keys-toggle").setAttribute("aria-label", keysOn ? "Hide the keys" : "Show the keys");
  }
  $("tp-keys-toggle").addEventListener("click", () => { keysOn = !keysOn; store("lam-term-keys", keysOn ? "1" : "0"); showKeys(); });
  // The rare keys: one more row over the pad, shown by the "more" key and gone again after one press.
  const more = $("tp-more"), moreToggle = $("tp-more-toggle");
  function showMore(on) {
    more.hidden = !on;
    moreToggle.setAttribute("aria-expanded", String(on));
  }
  // A held wheel key, arrow or Page key repeats, as on a keyboard (a wheel key: one notch at a time, so it glides). It stops when the finger lifts or slides off the key,
  // when the touch is taken over by the browser, and when the page goes to the background.
  let held = null;                 // { button, pointer, timer } while a repeating key is down
  function release() {
    if (!held) return;
    clearTimeout(held.timer);
    clearInterval(held.timer);
    held.button.classList.remove("down");
    held = null;
  }
  function press(b) {
    if (b === moreToggle) return showMore(more.hidden);
    sendKey(b.dataset.key);
    if (more.contains(b)) showMore(false);
  }
  let byPointer = false;
  keys.addEventListener("pointerdown", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    e.preventDefault();
    byPointer = true;
    release();
    if (navigator.vibrate) navigator.vibrate(8);        // a short tick under the finger, where the phone can
    press(b);
    if (!("repeat" in b.dataset)) return;
    try { b.releasePointerCapture(e.pointerId); } catch (err) { /* was not captured */ }      // so sliding off is noticed
    b.classList.add("down");
    const mine = held = { button: b, pointer: e.pointerId, timer: 0 };
    mine.timer = setTimeout(() => {
      if (held === mine) mine.timer = setInterval(() => sendKey(b.dataset.key, true), REPEAT_EVERY_MS);
    }, REPEAT_AFTER_MS);
  });
  for (const kind of ["pointerup", "pointercancel"]) addEventListener(kind, (e) => { if (held && e.pointerId === held.pointer) release(); });
  keys.addEventListener("pointermove", (e) => {
    if (!held || e.pointerId !== held.pointer) return;
    const r = held.button.getBoundingClientRect();
    if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) release();
  });
  keys.addEventListener("pointerout", (e) => {
    if (held && e.pointerId === held.pointer && !held.button.contains(e.relatedTarget)) release();
  });
  document.addEventListener("visibilitychange", () => { if (document.hidden) release(); });
  addEventListener("blur", release);
  keys.addEventListener("contextmenu", (e) => e.preventDefault());      // a long press is a held key here, not a menu
  keys.addEventListener("click", (e) => {            // keyboard and assistive-technology activation
    const b = e.target.closest("button");
    if (b && !byPointer) press(b);
    byPointer = false;
  });
  if (!VIEW) showKeys();

  // ---- keep everything above a phone's on-screen keyboard
  function fitViewport() {
    const vv = window.visualViewport;
    document.documentElement.style.setProperty("--tp-h", Math.round(vv ? vv.height : innerHeight) + "px");
    if (vv && vv.offsetTop) window.scrollTo(0, 0);
  }
  if (window.visualViewport) {
    visualViewport.addEventListener("resize", fitViewport);
    visualViewport.addEventListener("scroll", fitViewport);
    if (!VIEW) visualViewport.addEventListener("resize", watchKeyboard);
  }
  addEventListener("resize", fitViewport);
  if (!VIEW) addEventListener("resize", watchKeyboard);
  fitViewport();
  if (!VIEW) watchKeyboard();

  // ---- view only: a copy of the screen (colours kept), read again every second
  const ANSI16 = ["#2e3436", "#e05252", "#6aaf2e", "#d0a51e", "#5c8fd6", "#a97bb5", "#30a8aa", "#d3d7cf",
    "#6c6f6a", "#ff6b6b", "#9be64a", "#fce94f", "#8ab4f0", "#c9a0d6", "#5fe0e0", "#f4f4f2"];
  const TERM_FG = "#e4e4e4";              // (TERM_BG, the card both pages draw a terminal on, is set above)
  function colour256(n) {
    if (n < 16) return ANSI16[n];
    if (n >= 232) { const v = 8 + 10 * (n - 232); return `rgb(${v},${v},${v})`; }
    const lv = [0, 95, 135, 175, 215, 255];
    n -= 16;
    return `rgb(${lv[Math.floor(n / 36)]},${lv[Math.floor(n / 6) % 6]},${lv[n % 6]})`;
  }
  /** Apply one "ESC [ ... m" colour/style sequence to the running style. */
  function applySgr(st, params) {
    const p = params === "" ? [0] : params.split(";").map((x) => parseInt(x, 10) || 0);
    for (let i = 0; i < p.length; i++) {
      const c = p[i];
      if (c === 0) Object.assign(st, { fg: null, bg: null, bold: false, dim: false, italic: false, under: false, inv: false });
      else if (c === 1) st.bold = true;
      else if (c === 2) st.dim = true;
      else if (c === 3) st.italic = true;
      else if (c === 4) st.under = true;
      else if (c === 7) st.inv = true;
      else if (c === 22) st.bold = st.dim = false;
      else if (c === 23) st.italic = false;
      else if (c === 24) st.under = false;
      else if (c === 27) st.inv = false;
      else if (c >= 30 && c <= 37) st.fg = ANSI16[c - 30];
      else if (c >= 90 && c <= 97) st.fg = ANSI16[c - 82];
      else if (c >= 40 && c <= 47) st.bg = ANSI16[c - 40];
      else if (c >= 100 && c <= 107) st.bg = ANSI16[c - 92];
      else if (c === 39) st.fg = null;
      else if (c === 49) st.bg = null;
      else if ((c === 38 || c === 48) && p[i + 1] === 5) { st[c === 38 ? "fg" : "bg"] = colour256(p[i + 2] & 255); i += 2; }
      else if ((c === 38 || c === 48) && p[i + 1] === 2) {
        st[c === 38 ? "fg" : "bg"] = `rgb(${p[i + 2] & 255},${p[i + 3] & 255},${p[i + 4] & 255})`;
        i += 4;
      }
    }
  }
  /** Terminal text with colour codes -> DOM. Text goes in as text; only colours become styles. */
  function renderAnsi(text) {
    const frag = document.createDocumentFragment();
    const st = { fg: null, bg: null, bold: false, dim: false, italic: false, under: false, inv: false };
    const re = /\x1b\[([0-9;]*)([A-Za-z])|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[@-Z\\-_]/g;
    let pos = 0, m;
    const emit = (chunk) => {
      if (!chunk) return;
      const plain = !st.fg && !st.bg && !st.bold && !st.dim && !st.italic && !st.under && !st.inv;
      if (plain) { frag.appendChild(document.createTextNode(chunk)); return; }
      const span = document.createElement("span");
      span.textContent = chunk;
      const fg = st.inv ? (st.bg || TERM_BG) : st.fg, bg = st.inv ? (st.fg || TERM_FG) : st.bg;
      if (fg) span.style.color = fg;
      if (bg) span.style.backgroundColor = bg;
      if (st.bold) span.style.fontWeight = "700";
      if (st.dim) span.style.opacity = "0.6";
      if (st.italic) span.style.fontStyle = "italic";
      if (st.under) span.style.textDecoration = "underline";
      frag.appendChild(span);
    };
    while ((m = re.exec(text))) {
      emit(text.slice(pos, m.index));
      if (m[2] === "m") applySgr(st, m[1]);
      pos = re.lastIndex;
    }
    emit(text.slice(pos));
    return frag;
  }

  const shown = { last: null, cols: 0, busy: false, timer: 0, failed: false };
  let viewFont = Number(store("lam-view-font")) || 0;       // 0: whatever makes the session's width fit the window
  function clock(ts) {
    const d = new Date(ts * 1000);
    return pad(d.getHours()) + ":" + pad(d.getMinutes()) + ":" + pad(d.getSeconds());
  }
  function sizeScreen() {
    const pre = $("tp-screen");
    if (viewFont) { pre.style.fontSize = viewFont + "px"; return; }
    pre.style.fontSize = "13px";
    const probe = el("span", null, "0".repeat(40));
    pre.appendChild(probe);
    const perChar = probe.getBoundingClientRect().width / 40 / 13;      // width of one character per px of font size
    probe.remove();
    if (!perChar || !shown.cols) return;
    const room = $("tp-view").clientWidth - 26;
    pre.style.fontSize = Math.max(8, Math.min(14, room / (shown.cols * perChar))).toFixed(2) + "px";
  }
  function changeViewFont(delta) {
    const now = viewFont || Math.round(parseFloat(getComputedStyle($("tp-screen")).fontSize)) || 13;
    viewFont = Math.max(6, Math.min(24, now + delta));
    store("lam-view-font", String(viewFont));
    sizeScreen();
  }
  const atEnd = (box) => box.scrollHeight - box.scrollTop - box.clientHeight < 40;

  async function pollScreen() {
    if (!session || shown.busy || document.hidden) return;
    shown.busy = true;
    let problem = "", askCode = false;
    try {
      const r = await fetch("/api/terminal?session=" + encodeURIComponent(session), { cache: "no-store" });
      if (r.ok) {
        const d = await r.json();
        $("tp-live-label").textContent = "Live screen · " + d.w + "×" + d.h + " · read at " + clock(d.ts);
        if (d.text !== shown.last) {
          const box = $("tp-view");
          const follow = shown.last === null || atEnd(box);       // reading further up: do not pull the page down
          shown.last = d.text;
          shown.cols = d.w;
          $("tp-screen").replaceChildren(renderAnsi(d.text));
          sizeScreen();
          if (follow) box.scrollTop = box.scrollHeight;
        }
      } else if (r.status === 401) { problem = "This device needs the access code first."; askCode = true; }
      else if (r.status === 403) problem = "Terminal screens can only be viewed on the PC itself. To allow this device, set terminal_view = \"lan\" in the Agents Manager settings file.";
      else problem = "This tmux session is no longer running. Choose another one above.";
    } catch (e) { problem = "No answer from the Agents Manager."; }
    shown.busy = false;
    if (problem) { shown.failed = true; message(problem, null, askCode); }
    else if (shown.failed) { shown.failed = false; message(""); }
  }
  addEventListener("resize", () => { if (VIEW && shown.last !== null) sizeScreen(); });

  // ---- view only: earlier turns of the conversation, loaded on request from the session's own record
  const talk = { sid: null, start: null, end: null, busy: false, timer: 0, empty: 0 };
  function when(at) {
    const d = new Date(at);
    if (isNaN(d)) return "";
    const hm = pad(d.getHours()) + ":" + pad(d.getMinutes());
    return d.toDateString() === new Date().toDateString() ? hm : d.toLocaleDateString(undefined, { month: "short", day: "numeric" }) + ", " + hm;
  }
  function turn(item) {
    if (item.r === "did") return el("div", "turn did", item.t);            // something the agent did: one line
    const box = el("div", "turn " + (item.r === "you" ? "you" : "agent"));
    const at = item.at ? when(item.at) : "";
    box.append(el("div", "turn-who", (item.r === "you" ? "You" : "Agent") + (at ? " · " + at : "")), el("div", "turn-text", item.t));
    return box;
  }
  function talkNote(text) {
    $("tp-log-note").hidden = !text;
    $("tp-log-note").textContent = text;
  }
  /** which: "newest" (first look), "older" (further back), "newer" (what was said since). */
  async function loadTalk(which) {
    if (talk.busy || !session) return;
    talk.busy = true;
    const box = $("tp-view"), turns = $("tp-turns"), more = $("tp-earlier");
    let again = false;
    try {
      const where = which === "older" ? "&before=" + talk.start : which === "newer" ? "&after=" + talk.end : "";
      const r = await fetch("/api/conversation?session=" + encodeURIComponent(session) + where, { cache: "no-store" });
      if (!r.ok) {
        if (which !== "newer") { more.hidden = true; talkNote("There is no earlier conversation to read for this session."); }
        return;
      }
      const d = await r.json();
      if (which !== "newest" && d.sid !== talk.sid) { again = true; return; }       // a new conversation began here
      const nodes = d.items.map(turn);
      if (which === "newer") {
        const follow = atEnd(box);
        turns.append(...nodes);
        talk.end = d.end;
        if (follow) box.scrollTop = box.scrollHeight;
      } else {
        const fromEnd = box.scrollHeight - box.scrollTop;
        if (which === "newest") {
          turns.replaceChildren(...nodes);
          talk.sid = d.sid;
          talk.end = d.end;
        } else turns.prepend(...nodes);
        talk.start = d.start;
        more.textContent = "Load earlier";
        more.hidden = d.start === 0;
        talkNote(d.start === 0 ? "The conversation starts here." : "");
        box.scrollTop = box.scrollHeight - fromEnd;         // what was on screen stays where it was
        talk.empty = nodes.length ? 0 : talk.empty + 1;     // a stretch of the record with nothing to show:
        if (!nodes.length && d.start > 0 && talk.empty < 6) setTimeout(() => loadTalk("older"), 0);       // keep going
        if (!talk.timer) talk.timer = setInterval(() => { if (!document.hidden) loadTalk("newer"); }, 10000);
      }
    } catch (e) {
      if (which !== "newer") talkNote("No answer from the Agents Manager.");
    } finally {
      talk.busy = false;
      if (again) { talk.sid = talk.start = talk.end = null; loadTalk("newest"); }
    }
  }
  $("tp-earlier").addEventListener("click", () => loadTalk(talk.sid ? "older" : "newest"));
  if (VIEW && "IntersectionObserver" in window) {
    // Scrolling up is enough: when the button at the top comes into view, the page before it is fetched.
    new IntersectionObserver((seen) => { if (seen[0].isIntersecting) loadTalk(talk.sid ? "older" : "newest"); },
      { root: $("tp-view") }).observe($("tp-earlier"));
  }
  if (VIEW) {
    // Nothing typed or clicked here goes anywhere. Say so at the moment someone tries.
    let nudge = 0;
    const remind = () => {
      $("tp-viewnote").classList.add("nudge");
      clearTimeout(nudge);
      nudge = setTimeout(() => $("tp-viewnote").classList.remove("nudge"), 900);
    };
    addEventListener("keydown", (e) => {
      if (e.ctrlKey || e.metaKey || e.altKey || e.key.length !== 1 || e.key === " ") return;      // shortcuts and scrolling stay free
      if (e.target instanceof Element && e.target.closest("input, .tabs-list, .tp-bar")) return;
      remind();
    });
    $("tp-screen").addEventListener("click", () => { if (!String(getSelection())) remind(); });
  }

  // ---- which session

  function open(name) {
    session = name;
    document.title = name + (VIEW ? " · View only" : " · Terminal") + " · Lelelilo Agents Manager";
    message("");
    if (VIEW) {
      if (!shown.timer) { pollScreen(); shown.timer = setInterval(pollScreen, 1000); }
      return;
    }
    // The key shows the server that one of its own pages asks for the terminal (it comes with /api/me).
    // It is loaded once per session: a new key (the server restarted) must not reload a terminal in use.
    // (And again if it could not load with the key it was given: the monitor restarted just then.)
    if (frame.dataset.session !== name || (frame.dataset.k !== ttyKey && !term())) {
      frame.dataset.session = name;
      frame.dataset.k = ttyKey;
      frame.setAttribute("src", "/tty/?k=" + encodeURIComponent(ttyKey) + "&arg=" + encodeURIComponent(name));
      awaitTerm();
    }
  }

  let misses = 0;             // answers in a row that did not have the session that is on screen
  async function refresh(first) {
    let snap = null, me = null;
    try {
      // Not peek=1: the tabs show what every agent is doing, so this page counts as someone watching
      // and the monitor keeps the states fresh.
      const [a, b] = await Promise.all([fetch("/api/snapshot", window.lamAsk()), fetch("/api/me", { cache: "no-store" })]);
      // The app was updated while this page was open (fresh.js). Loading the page again would cut the terminal
      // off under your hands, so it waits until the page is out of sight, or has no terminal on it.
      if (window.lamOld(a) && (document.hidden || !term())) { location.reload(); return; }
      if (a.ok) snap = await a.json();
      if (b.ok) me = await b.json();
    } catch (e) { /* handled below */ }
    if (window.lamIcon) window.lamIcon(snap);         // the tab's icon: who is waiting, how the PC is (tab.js)
    if (!snap || !me) {
      if (first) message("No answer from the Agents Manager.");
      return;
    }
    if (me.k) ttyKey = me.k;
    const t = snap.terminals || { sessions: [] };
    const list = (t.sessions || []).filter((x) => x.openable);
    const agents = new Map(snap.agents.map((a) => [a.id, a]));
    const showCurrent = () => {           // the tabs, with this session's the raised one, and the switch between the two modes
      const cur = list.find((x) => x.name === session);
      const agent = cur && cur.agent ? agents.get(cur.agent) : null;
      if (window.lamTabs) window.lamTabs($("tp-tabs"), { sessions: list, agents, ts: snap.ts, href: here, current: cur ? session : "" });
      showModes(cur ? session : "", me, !!t.live);
      $("tp-log").hidden = !(VIEW && agent && agent.kind === "claude");
    };
    showCurrent();
    const may = VIEW ? me.watch : me.type;
    if (may === 403) {
      return message(VIEW ? "Terminal screens can only be viewed on the PC itself. To allow this device, set terminal_view = \"lan\" in the Agents Manager settings file."
        : "Terminals can only be opened on the PC itself. To allow this device, set terminal_type = \"lan\" in the Agents Manager settings file.");
    }
    if (may === 401) return message("This device needs the access code first.", null, true);
    if (may === 404) return message(VIEW ? "Watching terminals is switched off in the Agents Manager settings." : "Terminals are switched off in the Agents Manager settings.");
    // One odd answer (tmux slow to list its sessions, the service's socket looked for at a bad moment) is not the
    // end of a terminal that is on screen: taking it away also closes a phone's keyboard. Only a second one in a row is.
    const there = (VIEW || t.live) && !!session && list.some((x) => x.name === session);
    const showing = $("tp-msg").hidden && !(VIEW ? $("tp-view") : frame).hidden;
    if (there) misses = 0;
    else if (!first && showing && ++misses < 2) return;
    if (!VIEW && !t.live) return message("The terminal service is not running. On the PC, in the lelelilo-agents-manager folder, run:", "./install-terminal.sh");
    if (!list.length) return message("No tmux sessions are running. Start one on the PC, then it appears here:", "tmux new -s work");
    if (!session || !NAME_OK.test(session) || !list.some((x) => x.name === session)) {
      if (JUST_MADE && Date.now() - JUST_MADE < 15000 && NAME_OK.test(session)) {       // not on the list yet: it will be
        if (first) fetch("/api/snapshot?rescan=1", window.lamAsk()).catch(() => { /* it shows up on its own */ });
        return open(session);
      }
      if (first && session && NAME_OK.test(session)) return message("There is no tmux session named \"" + session + "\". Choose one above.");
      if (!first && session) return message("The session \"" + session + "\" has ended. Choose another one above.");
      session = list[0].name;
    }
    showCurrent();                         // again: the session may just have been chosen above
    if (first || !VIEW || !shown.failed) open(session);
  }
  refresh(true);
  setInterval(() => { if (!document.hidden) refresh(false); }, 3000);
})();
