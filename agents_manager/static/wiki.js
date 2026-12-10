"use strict";
// The wiki of saved links (wiki.html). Everything on screen comes from the address and from four answers of the
// server: the list of notes (/api/wiki/index), one note (/api/wiki/note), a search through the notes' text
// (/api/wiki/search) and what the ingest is doing (/api/wiki/status, /api/wiki/log). Text only ever goes in as
// text: a note's Markdown is turned into elements here, one by one.
// Adding links and starting the ingest are asked of the terminal service (terminal/attach.sh), as on the main page.
(() => {
  const $ = (id) => document.getElementById(id);
  const SVG = "http://www.w3.org/2000/svg";

  function el(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined && text !== null) e.textContent = String(text);
    return e;
  }
  function icon(name, cls) {
    const s = document.createElementNS(SVG, "svg");
    s.setAttribute("class", "glyph" + (cls ? " " + cls : ""));
    s.setAttribute("viewBox", "0 0 24 24");
    s.setAttribute("aria-hidden", "true");
    const u = document.createElementNS(SVG, "use");
    u.setAttribute("href", "#g-" + name);
    s.appendChild(u);
    return s;
  }
  function anchor(href, cls, text) { const a = el("a", cls, text); a.href = href; return a; }
  function button(cls, text, onClick) {
    const b = el("button", cls, text);
    b.type = "button";
    if (onClick) b.addEventListener("click", onClick);
    return b;
  }

  // ------------------------------------------------------------------------------------------- what is what
  const TYPES = [
    { key: "all", label: "Everything", many: "notes", icon: "all" },
    { key: "post", label: "Posts", many: "posts", icon: "post" },
    { key: "tool", label: "Tools & repos", many: "tools", icon: "tool" },
    { key: "topic", label: "Topics", many: "topics", icon: "topic" },
    { key: "person", label: "People", many: "people", icon: "user" },
    { key: "page", label: "Reports & pages", many: "pages", icon: "page" },
  ];
  const TYPE = Object.fromEntries(TYPES.map((t) => [t.key, t]));
  const PLATFORMS = { x: "X", instagram: "Instagram", youtube: "YouTube", web: "Website", github: "GitHub" };
  const KINDS = { repo: "GitHub repo", product: "Product", service: "Service", library: "Library", model: "Model",
                  site: "Website", company: "Company", technique: "Technique", other: "Other" };
  const typeOf = (r) => (r.type === "post" || r.type === "tool" || r.type === "topic" || r.type === "person") ? r.type : "page";
  const shown = (r) => (r.type === "post" && r.title) ? r.title : r.name;
  const DAY = 864e5;
  const daysAgo = (d) => { const t = typeof d === "string" ? Date.parse(d) : NaN; return isNaN(t) ? Infinity : (Date.now() - t) / DAY; };

  // Filters, by what is listed. A group of values (`values`) keeps notes with any of the chosen ones; a group of
  // options (`test`) keeps notes that pass every chosen one; `single` takes one choice at a time.
  const TOPIC = { key: "topic", label: "Topic", values: (r) => r.topics || [], top: 8 };
  const FACETS = {
    all: [
      { key: "type", label: "Kind of note", values: (r) => [typeOf(r)], name: (v) => (TYPE[v] || {}).label || v },
      TOPIC,
      { key: "show", label: "Show only", options: [["review", "Flagged for a safety review"]], test: (r) => r.safety === "review" },
    ],
    post: [
      { key: "platform", label: "Platform", values: (r) => r.platform ? [r.platform] : [], name: (v) => PLATFORMS[v] || v },
      TOPIC,
      { key: "saved", label: "Saved", single: true, options: [["7", "In the last week"], ["30", "In the last month"], ["90", "In the last 3 months"]],
        test: (r, v) => daysAgo(r.saved) <= +v },
      { key: "show", label: "Show only", options: [["review", "Flagged for a safety review"], ["transcript", "Videos that need a transcript"], ["again", "Saved more than once"]],
        test: (r, v) => v === "review" ? r.safety === "review" : v === "transcript" ? !!r.needs_transcript : (r.saved_times || 0) > 1 },
      { key: "author", label: "Author", values: (r) => r.author ? [r.author] : [], top: 8 },
    ],
    tool: [
      { key: "kind", label: "Kind", values: (r) => [r.kind || "other"], name: (v) => KINDS[v] || v },
      TOPIC,
      { key: "stars", label: "GitHub stars", single: true, options: [["100", "100 or more"], ["1000", "1,000 or more"], ["10000", "10,000 or more"]],
        test: (r, v) => (r.stars || 0) >= +v },
      { key: "lang", label: "Language", values: (r) => r.language ? [r.language] : [], top: 8 },
      { key: "show", label: "Show only", options: [["active", "Updated in the last 3 months"], ["direct", "Saved directly"], ["live", "Not archived"], ["review", "Flagged for a safety review"]],
        test: (r, v) => v === "active" ? daysAgo(r.last_push) <= 92 : v === "direct" ? (r.saved_times || 0) > 0 : v === "live" ? !r.archived : r.safety === "review" },
    ],
    topic: [],
    person: [{ key: "platform", label: "Platform", values: (r) => r.platform ? [r.platform] : [], name: (v) => PLATFORMS[v] || v }],
    page: [],
  };
  // Filters a note's buttons can set that have no group of their own (they show as a chip).
  const EXTRA = [{ key: "uses", label: "Mentions", values: (r) => r.tools || [] }];
  const FILTER_KEYS = [...new Set([...Object.values(FACETS).flat(), ...EXTRA].map((f) => f.key))];

  const SORTS = {
    all: [["az", "A–Z", null]],
    post: [["saved", "Newest saved", (r) => r.saved || ""], ["posted", "Newest posted", (r) => r.posted || ""], ["likes", "Most liked", (r) => r.likes || 0],
           ["views", "Most viewed", (r) => r.views || 0], ["bookmarks", "Most bookmarked", (r) => r.bookmarks || 0], ["az", "A–Z", null]],
    tool: [["stars", "Most stars", (r) => r.stars || 0], ["active", "Recently updated", (r) => r.last_push || ""], ["created", "Newest repos", (r) => r.created || ""],
           ["saved", "Saved most often", (r) => r.saved_times || 0], ["az", "A–Z", null]],
    topic: [["posts", "Most posts", (r) => r.sources || 0], ["tools", "Most tools", (r) => r.tools_count || 0], ["az", "A–Z", null]],
    person: [["saved", "Most saved posts", (r) => r.saved_posts || 0], ["followers", "Most followers", (r) => r.followers || 0], ["az", "A–Z", null]],
    page: [["az", "A–Z", null]],
  };
  // The vault's own saved views (views/*.base), as lists here.
  const BASES = {
    "all-saved": { v: "browse", t: "post", sort: "saved", f: {} },
    "repos-by-stars": { v: "browse", t: "tool", sort: "stars", f: { kind: ["repo"] } },
    "top-posts": { v: "browse", t: "post", sort: "likes", f: {} },
    "needs-review": { v: "browse", t: "all", sort: "", f: { show: ["review"] } },
  };

  // ------------------------------------------------------------------------------------------- numbers and dates
  function compact(n) {
    if (typeof n !== "number" || !isFinite(n)) return "";
    const a = Math.abs(n);
    if (a >= 1e9) return (n / 1e9).toFixed(a >= 1e10 ? 0 : 1).replace(/\.0$/, "") + "B";
    if (a >= 1e6) return (n / 1e6).toFixed(a >= 1e7 ? 0 : 1).replace(/\.0$/, "") + "M";
    if (a >= 1e4) return Math.round(n / 1e3) + "k";
    if (a >= 1e3) return (n / 1e3).toFixed(1).replace(/\.0$/, "") + "k";
    return String(n);
  }
  const full = (n) => typeof n === "number" ? n.toLocaleString("en-US") : "";
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  function day(d) {
    const m = typeof d === "string" ? /^(\d{4})-(\d{2})-(\d{2})/.exec(d) : null;
    if (!m) return "";
    const thisYear = String(new Date().getFullYear()) === m[1];
    return +m[3] + " " + MONTHS[+m[2] - 1] + (thisYear ? "" : " " + m[1]);
  }
  function ago(d) {
    const n = daysAgo(d);
    if (!isFinite(n)) return "";
    if (n < 1) return "today";
    if (n < 2) return "yesterday";
    if (n < 45) return Math.floor(n) + " days ago";
    if (n < 365) return Math.round(n / 30.4) + " months ago";
    return day(d);
  }
  function since(sec) {
    if (!sec) return "";
    const s = Date.now() / 1000 - sec;
    if (s < 90) return "just now";
    if (s < 3600) return Math.round(s / 60) + " min ago";
    if (s < 86400) return Math.round(s / 3600) + " h ago";
    return Math.round(s / 86400) + " days ago";
  }
  const fold = (s) => String(s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
  // A query value the server's request line accepts: encodeURIComponent leaves ! ' ( ) * as they are.
  const enc = (s) => encodeURIComponent(s).replace(/[!'()*]/g, (c) => "%" + c.charCodeAt(0).toString(16).toUpperCase());

  // ------------------------------------------------------------------------------------------- the address
  let route = { v: "home", t: "all", q: "", sort: "", n: "", f: {} };
  let moves = 0;                  // places this page has gone to itself (so Back stays inside the wiki)

  function parseHash() {
    const h = location.hash.slice(1);
    const at = h.indexOf("?");
    const view = at >= 0 ? h.slice(0, at) : h;
    const p = new URLSearchParams(at >= 0 ? h.slice(at + 1) : "");
    const r = { v: view === "browse" ? "browse" : "home", t: p.get("t") || "all", q: (p.get("q") || "").slice(0, 80),
                sort: p.get("sort") || "", n: p.get("n") || "", f: {} };
    if (!TYPE[r.t]) r.t = "all";
    for (const key of FILTER_KEYS) {
      const all = p.getAll(key).filter(Boolean);
      if (all.length) r.f[key] = [...new Set(all)].slice(0, 30);
    }
    return r;
  }
  function hashOf(r) {
    const p = new URLSearchParams();
    if (r.v === "browse") {
      if (r.t !== "all") p.set("t", r.t);
      if (r.q) p.set("q", r.q);
      if (r.sort) p.set("sort", r.sort);
      for (const [k, vs] of Object.entries(r.f || {})) for (const v of vs) p.append(k, v);
    }
    if (r.n) p.set("n", r.n);
    const s = p.toString();
    return "#" + r.v + (s ? "?" + s : "");
  }
  const withRoute = (changes) => Object.assign({}, route, { f: Object.assign({}, route.f) }, changes);
  const href = (changes) => hashOf(withRoute(changes));
  function go(changes, replace) {
    const h = hashOf(withRoute(changes));
    if (h === location.hash) return;
    if (replace) history.replaceState(null, "", h);
    else { history.pushState(null, "", h); moves++; }
    onRoute();
  }
  function browseHref(t, f, sort) { return hashOf({ v: "browse", t, q: "", sort: sort || "", n: "", f: f || {} }); }
  // In-page links move inside the wiki: counted, so the note's Back button can use the browser's own Back.
  document.addEventListener("click", (e) => {
    const a = e.target.closest && e.target.closest("a[href^='#']");
    if (a && !e.defaultPrevented && e.button === 0 && !e.metaKey && !e.ctrlKey && !e.shiftKey) moves++;
  });

  // ------------------------------------------------------------------------------------------- the notes
  let idx = null;                 // { stamp, rows, byName, byId, byUrl, n: {type: count} }
  let me = { type: 404 };
  let status = null;

  function urlKey(u) {
    let m;
    try { m = new URL(u); } catch (e) { return ""; }
    const host = m.hostname.toLowerCase().replace(/^(www|m|mobile)\./, "");
    const path = m.pathname.replace(/\/+$/, "");
    let k;
    if ((host === "x.com" || host === "twitter.com") && (k = /\/status\/(\d+)/.exec(path))) return "x:" + k[1];
    if (host === "instagram.com" && (k = /\/(?:p|reel|reels|tv)\/([^/]+)/.exec(path))) return "ig:" + k[1];
    if (host === "youtube.com" && m.searchParams.get("v")) return "yt:" + m.searchParams.get("v");
    if (host === "youtube.com" && (k = /\/shorts\/([^/]+)/.exec(path))) return "yt:" + k[1];
    if (host === "youtu.be") return "yt:" + path.slice(1);
    if (host === "github.com" && (k = /^\/([^/]+\/[^/]+)/.exec(path))) return "gh:" + k[1].toLowerCase();
    return host + path.toLowerCase();
  }

  function buildIndex(data) {
    const rows = Array.isArray(data.notes) ? data.notes : [];
    const out = { stamp: data.stamp, vault: data.vault || "", rows, byName: new Map(), byId: new Map(), byUrl: new Map(), n: {} };
    for (const r of rows) {
      r.group = typeOf(r);
      out.byName.set(r.name, r);
      out.byId.set(r.id, r);
      out.n[r.group] = (out.n[r.group] || 0) + 1;
      if (r.url && (r.type === "post" || r.type === "tool")) out.byUrl.set(urlKey(r.url), r);
      r.hayTitle = fold(shown(r) + " " + r.name);
      r.hay = fold([shown(r), r.name, r.summary, r.author, r.repo, r.full_name, r.handle, r.language, r.kind,
                    (r.topics || []).join(" "), (r.tools || []).join(" "), PLATFORMS[r.platform]].filter(Boolean).join(" \n "));
    }
    out.n.all = rows.length;
    return out;
  }

  async function loadIndex() {
    const r = await fetch("/api/wiki/index");
    if (!r.ok) throw new Error(r.status === 404 ? "The wiki is not set up on this PC." : "The wiki could not be read (" + r.status + ").");
    const data = await r.json();
    if (idx && idx.stamp === data.stamp) return false;
    idx = buildIndex(data);
    notes.clear();
    listKey = "";
    homeStamp = "";
    return true;
  }

  // ------------------------------------------------------------------------------------------- filtering
  const facetsOf = (t) => FACETS[t] || [];
  function terms(q) { return fold(q).split(/\s+/).filter(Boolean).slice(0, 8); }

  function passes(r, t, f, words, skip) {
    if (t !== "all" && r.group !== t) return false;
    for (const w of words) if (!r.hay.includes(w)) return false;
    for (const fc of [...facetsOf(t), ...EXTRA]) {
      if (fc.key === skip) continue;
      const chosen = f[fc.key];
      if (!chosen || !chosen.length) continue;
      if (fc.values) {
        const have = fc.values(r);
        if (!chosen.some((c) => have.includes(c))) return false;
      } else if (fc.single) {
        if (!fc.test(r, chosen[0])) return false;
      } else if (!chosen.every((c) => fc.test(r, c))) return false;
    }
    return true;
  }
  function score(r, words) {
    let s = 0;
    for (const w of words) {
      if (r.hayTitle.startsWith(w)) s += 8;
      else if (r.hayTitle.includes(" " + w)) s += 6;
      else if (r.hayTitle.includes(w)) s += 4;
      else s += 1;
    }
    if (r.group === "topic") s += 2;
    return s;
  }
  function sortRows(rows, t, sortKey, words) {
    if (sortKey === "match" && words.length) {
      const pop = (r) => (r.likes || 0) + (r.stars || 0) * 3 + (r.sources || 0) * 50;
      return rows.map((r) => [score(r, words), pop(r), r]).sort((a, b) => b[0] - a[0] || b[1] - a[1]).map((x) => x[2]);
    }
    const entry = (SORTS[t] || SORTS.all).find((s) => s[0] === sortKey) || (SORTS[t] || SORTS.all)[0];
    const key = entry[2];
    const byName = (a, b) => shown(a).localeCompare(shown(b), "en", { sensitivity: "base" });
    if (!key) return rows.slice().sort(byName);
    return rows.slice().sort((a, b) => {
      const x = key(a), y = key(b);
      return (x < y ? 1 : x > y ? -1 : 0) || byName(a, b);
    });
  }
  const sortChoices = (t, words) => (words.length ? [["match", "Best match", null]] : []).concat(SORTS[t] || SORTS.all);
  function currentSort(t, words) {
    const choices = sortChoices(t, words);
    return choices.some((c) => c[0] === route.sort) ? route.sort : choices[0][0];
  }

  // ------------------------------------------------------------------------------------------- cards
  function metric(name, value, title) {
    const s = el("span", "wk-metric");
    s.title = title;
    s.append(icon(name), compact(value));
    return s;
  }
  function badge(text, cls) { return el("span", "wk-badge" + (cls ? " " + cls : ""), text); }

  function card(r, opts) {
    const o = opts || {};
    const li = el("li", "wk-card g-" + r.group + (route.n === r.name ? " on" : ""));
    const a = anchor(o.href || href({ n: r.name }), "wk-card-link");
    const top = el("div", "wk-card-top");
    if (r.group === "post") {
      top.append(badge(PLATFORMS[r.platform] || "Post", "p-" + (r.platform || "web")));
      if (r.author) top.append(el("span", "wk-card-who", r.author));
      if (r.saved) top.append(el("span", "wk-card-when", "saved " + day(r.saved)));
    } else if (r.group === "tool") {
      top.append(badge(KINDS[r.kind] || "Tool", "k-" + (r.kind || "other")));
      if (r.language) top.append(el("span", "wk-card-who", r.language));
      if (r.last_push) top.append(el("span", "wk-card-when", "updated " + ago(r.last_push)));
    } else if (r.group === "person") {
      top.append(badge(PLATFORMS[r.platform] || "Person", "p-" + (r.platform || "web")));
      if (r.full_name && r.full_name !== r.name) top.append(el("span", "wk-card-who", r.full_name));
    } else if (r.group === "topic") {
      top.append(badge("Topic", "k-topic"));
    } else {
      top.append(badge(r.type === "report" ? "Report" : "Page", "k-page"));
    }
    if (r.safety === "review") {
      const w = el("span", "wk-flag", "review");
      w.prepend(icon("warn"));
      w.title = "Flagged for a safety review";
      top.append(w);
    }
    a.append(top, el("span", "wk-card-title", shown(r)));
    if (o.snippet) a.append(el("span", "wk-card-text", o.snippet));
    else if (r.summary && !o.short) a.append(el("span", "wk-card-text", r.summary));
    const foot = el("span", "wk-card-foot");
    if (r.group === "post") {
      if (r.likes) foot.append(metric("heart", r.likes, full(r.likes) + " likes"));
      if (r.views) foot.append(metric("eye", r.views, full(r.views) + " views"));
      if (r.bookmarks) foot.append(metric("bookmark", r.bookmarks, full(r.bookmarks) + " bookmarks"));
      if (r.needs_transcript) { const m = el("span", "wk-metric"); m.title = "The useful part is spoken: needs a transcript"; m.append(icon("mic"), "talk"); foot.append(m); }
    } else if (r.group === "tool") {
      if (r.stars) foot.append(metric("star", r.stars, full(r.stars) + " stars on GitHub"));
      if (r.archived) foot.append(el("span", "wk-metric", "archived"));
    } else if (r.group === "topic") {
      foot.append(el("span", "wk-metric", (r.sources || 0) + " posts · " + (r.tools_count || 0) + " tools"));
    } else if (r.group === "person") {
      if (r.saved_posts) foot.append(el("span", "wk-metric", r.saved_posts + (r.saved_posts === 1 ? " saved post" : " saved posts")));
      if (r.followers) foot.append(el("span", "wk-metric", compact(r.followers) + " followers"));
    }
    if (!o.short) for (const t of (r.topics || []).slice(0, 2)) foot.append(el("span", "tag", t));
    if (foot.childNodes.length) a.append(foot);
    li.append(a);
    return li;
  }

  // ------------------------------------------------------------------------------------------- the side rail
  function renderSections() {
    const nav = $("sections");
    const items = [["home", "Home", "home", "#home"]].concat(TYPES.map((t) => [t.key, t.label, t.icon, browseHref(t.key)]));
    nav.replaceChildren(...items.map(([key, label, ic, h]) => {
      const a = anchor(h, "wk-section");
      const here = key === "home" ? route.v === "home" : (route.v === "browse" && route.t === key);
      a.setAttribute("aria-current", here ? "page" : "false");
      a.append(icon(ic), el("span", null, label));
      if (idx && key !== "home") a.append(el("b", "wk-count", idx.n[key] || 0));
      return a;
    }));
    const dockKey = route.v === "home" ? "home" : route.t;
    for (const a of document.querySelectorAll("#dock [data-dock]")) a.setAttribute("aria-current", a.dataset.dock === dockKey ? "page" : "false");
  }

  // ------------------------------------------------------------------------------------------- the list
  let listKey = "";
  let listRows = [];
  let listShown = 0;
  const PAGE = 60;
  const expanded = new Set();     // filter groups showing all their values
  const scrollAt = new Map();     // list address -> where the page was scrolled to

  function setFilter(key, value, on, single) {
    const f = Object.assign({}, route.f);
    let now = (f[key] || []).filter((v) => v !== value);
    if (on) now = single ? [value] : now.concat(value);
    if (now.length) f[key] = now; else delete f[key];
    go({ f, v: "browse" }, true);
  }

  function renderFacets(into) {
    const t = route.t;
    const words = terms(route.q);
    const groups = facetsOf(t);
    into.replaceChildren();
    if (!idx) return;
    if (!groups.length) {
      into.append(el("p", "wk-facets-none", t === "topic" ? "Pick a topic to read its overview and the posts and tools in it." : ""));
      return;
    }
    for (const fc of groups) {
      const chosen = route.f[fc.key] || [];
      const base = idx.rows.filter((r) => passes(r, t, route.f, words, fc.key));
      let opts;
      if (fc.values) {
        const counts = new Map();
        for (const r of base) for (const v of new Set(fc.values(r))) counts.set(v, (counts.get(v) || 0) + 1);
        for (const c of chosen) if (!counts.has(c)) counts.set(c, 0);
        opts = [...counts].sort((a, b) => b[1] - a[1] || String(a[0]).localeCompare(String(b[0])))
          .map(([v, n]) => [v, fc.name ? fc.name(v) : v, n]);
      } else {
        opts = fc.options.map(([v, label]) => [v, label, base.filter((r) => fc.test(r, v)).length]);
      }
      if (!opts.length) continue;
      const box = el("div", "wk-facet");
      box.append(el("h3", null, fc.label));
      const list = el("div", "wk-opts");
      const limit = fc.top && !expanded.has(fc.key) ? fc.top : Infinity;
      let hidden = 0;
      opts.forEach(([v, label, n], k) => {
        const on = chosen.includes(v);
        if (k >= limit && !on) { hidden++; return; }
        const b = button("wk-opt" + (n || on ? "" : " none"), null, () => setFilter(fc.key, v, !on, fc.single));
        b.setAttribute("aria-pressed", on ? "true" : "false");
        b.append(el("span", "wk-opt-label", label), el("b", "wk-opt-n", n));
        b.title = label;
        list.append(b);
      });
      box.append(list);
      if (hidden || (fc.top && expanded.has(fc.key))) {
        box.append(button("wk-opt-more", hidden ? "Show all " + opts.length : "Show fewer", () => {
          if (expanded.has(fc.key)) expanded.delete(fc.key); else expanded.add(fc.key);
          renderFacets($("facets-rail"));
          if ($("filter-sheet").open) renderFacets($("facets-sheet"));
        }));
      }
      into.append(box);
    }
  }

  function filterLabel(key, value) {
    const fc = [...facetsOf(route.t), ...EXTRA].find((f) => f.key === key);
    if (!fc) return value;
    if (fc.options) return (fc.options.find((o) => o[0] === value) || [0, value])[1];
    return (fc.name ? fc.name(value) : value);
  }
  function activeFilters() {
    const known = new Set([...facetsOf(route.t), ...EXTRA].map((f) => f.key));
    const out = [];
    for (const [k, vs] of Object.entries(route.f)) if (known.has(k)) for (const v of vs) out.push([k, v]);
    return out;
  }

  function renderBrowse() {
    const key = hashOf(withRoute({ n: "" }));
    const t = route.t;
    const words = terms(route.q);
    renderFacets($("facets-rail"));
    if ($("filter-sheet").open) renderFacets($("facets-sheet"));
    if (key === listKey) { markOn(); return; }
    listKey = key;
    // the kinds of list
    $("types").replaceChildren(...TYPES.map((x) => {
      const a = anchor(hashOf(withRoute({ t: x.key, sort: "", n: "", f: keepFilters(x.key) })), "wk-type");
      a.setAttribute("role", "tab");
      a.setAttribute("aria-selected", x.key === t ? "true" : "false");
      a.append(el("span", null, x.label), el("b", "wk-count", idx.n[x.key] || 0));
      return a;
    }));
    const rows = idx.rows.filter((r) => passes(r, t, route.f, words, null));
    const sortKey = currentSort(t, words);
    listRows = sortRows(rows, t, sortKey, words);
    const total = idx.n[t] || 0;
    const what = TYPE[t];
    $("list-title").replaceChildren(
      document.createTextNode(route.q ? "“" + route.q + "”" : what.label),
      el("span", "wk-list-n", route.q ? " · " + listRows.length + " in " + what.label.toLowerCase()
        : listRows.length === total ? " · " + total : " · " + listRows.length + " of " + total));
    // sorting
    const sel = $("sort");
    sel.replaceChildren(...sortChoices(t, words).map(([v, label]) => { const o = el("option", null, label); o.value = v; return o; }));
    sel.value = sortKey;
    // what is filtered
    const act = activeFilters();
    const chips = $("chips");
    chips.replaceChildren(...act.map(([k, v]) => {
      const b = button("wk-chip", null, () => setFilter(k, v, false));
      const fc = [...facetsOf(t), ...EXTRA].find((f) => f.key === k);
      b.append(el("span", "wk-chip-k", fc ? fc.label + ":" : ""), el("span", null, filterLabel(k, v)), icon("x"));
      b.setAttribute("aria-label", "Remove filter " + filterLabel(k, v));
      return b;
    }));
    if (act.length > 1) chips.append(button("wk-chip clear", "Clear all", () => go({ f: {} }, true)));
    $("filter-btn-label").textContent = act.length ? "Filters (" + act.length + ")" : "Filters";
    $("filter-btn").hidden = !facetsOf(t).length;
    // the notes
    listShown = 0;
    $("results").replaceChildren();
    $("results").className = "wk-results" + (t === "topic" ? " grid" : "");
    showMore();
    const empty = $("empty");
    empty.hidden = listRows.length > 0;
    if (!listRows.length) {
      empty.replaceChildren(el("p", null, "Nothing here matches."));
      const ways = el("div", "wk-empty-ways");
      if (act.length) ways.append(button("btn small", "Clear the filters", () => go({ f: {} }, true)));
      if (t !== "all") ways.append(anchor(hashOf(withRoute({ t: "all", n: "", f: {} })), "btn small", "Look in everything"));
      empty.append(ways);
    }
    fullText(words);
  }
  function keepFilters(t) {          // filters that still mean something in the other list
    const keys = new Set(facetsOf(t).map((f) => f.key));
    const f = {};
    for (const [k, v] of Object.entries(route.f)) if (keys.has(k) && k !== "show") f[k] = v;
    return f;
  }
  function showMore() {
    const ol = $("results");
    const next = listRows.slice(listShown, listShown + PAGE);
    ol.append(...next.map((r) => card(r)));
    listShown += next.length;
    $("more").hidden = listShown >= listRows.length;
    $("more").textContent = "Show more (" + (listRows.length - listShown) + ")";
  }
  function markOn() {
    for (const li of document.querySelectorAll(".wk-card.on")) li.classList.remove("on");
    if (!route.n) return;
    const r = idx && idx.byName.get(route.n);
    if (!r) return;
    for (const a of document.querySelectorAll("#browse .wk-card-link")) {
      if (a.getAttribute("href") === href({ n: r.name })) a.parentElement.classList.add("on");
    }
  }

  let ftTimer = 0, ftAsked = "";
  function fullText(words) {
    clearTimeout(ftTimer);
    const box = $("fulltext");
    const q = route.q.trim();
    if (q.length < 3) { box.hidden = true; ftAsked = ""; return; }
    ftTimer = setTimeout(async () => {
      let v = q;
      while (enc(v).length > 240) v = v.slice(0, -1);
      ftAsked = v;
      try {
        const r = await fetch("/api/wiki/search?q=" + enc(v), { cache: "no-store" });
        if (!r.ok || ftAsked !== v) return;
        const got = await r.json();
        const inList = new Set(listRows.map((x) => x.id));
        const hits = (got.hits || []).filter((h) => !inList.has(h.id) && idx.byId.has(h.id)).slice(0, 20);
        $("fulltext-list").replaceChildren(...hits.map((h) => card(idx.byId.get(h.id), { snippet: h.snippet })));
        box.hidden = !hits.length;
        $("fulltext-title").textContent = listRows.length ? "Also found inside notes" : "Found inside notes";
        if (hits.length && !listRows.length) $("empty").hidden = true;
      } catch (e) { /* the list above still stands */ }
    }, words.length ? 250 : 0);
  }

  // ------------------------------------------------------------------------------------------- home
  let homeStamp = "";
  function section(title, more, body) {
    const s = el("section", "wk-block");
    const head = el("div", "wk-block-head");
    head.append(el("h2", null, title));
    if (more) head.append(anchor(more[1], "wk-see-all", more[0]));
    s.append(head, body);
    return s;
  }
  function renderHome() {
    const stamp = idx.stamp + "|" + (status ? JSON.stringify([status.run && status.run.state, status.inbox && status.inbox.length]) : "");
    if (stamp === homeStamp) return;
    homeStamp = stamp;
    const home = $("home");
    const rows = idx.rows;
    const posts = rows.filter((r) => r.group === "post");
    const tools = rows.filter((r) => r.group === "tool");
    const hero = el("div", "wk-hero");
    hero.append(el("h1", null, "Saved links"));
    const counts = el("p", "wk-hero-counts");
    for (const t of TYPES.slice(1, 5)) {
      counts.append(anchor(browseHref(t.key), null, (idx.n[t.key] || 0) + " " + t.many));
    }
    const newest = posts.reduce((m, r) => (r.saved || "") > m ? r.saved : m, "");
    if (newest) counts.append(el("span", "muted", "last saved " + day(newest)));
    hero.append(counts);
    home.replaceChildren(hero, runCard());
    // topics: the way in
    const topics = sortRows(rows.filter((r) => r.group === "topic"), "topic", "posts", []);
    const grid = el("ol", "wk-topic-grid");
    for (const r of topics) {
      const li = el("li");
      const a = anchor(href({ n: r.name }), "wk-topic");
      a.append(el("span", "wk-topic-name", r.name), el("span", "wk-topic-text", r.summary || ""),
               el("span", "wk-topic-n", (r.sources || 0) + " posts · " + (r.tools_count || 0) + " tools"));
      li.append(a);
      grid.append(li);
    }
    home.append(section("Topics", ["All topics", browseHref("topic")], grid));
    const few = (list, n) => { const ol = el("ol", "wk-results grid"); ol.append(...list.slice(0, n).map((r) => card(r))); return ol; };
    home.append(section("Recently saved", ["All posts", browseHref("post", {}, "saved")], few(sortRows(posts, "post", "saved", []), 6)));
    home.append(section("Most-starred repos", ["All repos", browseHref("tool", { kind: ["repo"] }, "stars")],
      few(sortRows(tools.filter((r) => r.kind === "repo"), "tool", "stars", []), 6)));
    home.append(section("Most-liked posts", ["More", browseHref("post", {}, "likes")], few(sortRows(posts, "post", "likes", []), 6)));
    const people = sortRows(rows.filter((r) => r.group === "person"), "person", "saved", []).slice(0, 14);
    const pl = el("div", "wk-people");
    for (const r of people) {
      const a = anchor(href({ n: r.name }), "wk-person");
      a.append(el("span", null, r.name), el("b", null, r.saved_posts || 0));
      a.title = (r.full_name || r.name) + " · " + (r.saved_posts || 0) + " saved posts";
      pl.append(a);
    }
    home.append(section("People you save most", ["All people", browseHref("person")], pl));
    // what needs a look, and the vault's own pages
    const review = rows.filter((r) => r.safety === "review").length;
    const talk = posts.filter((r) => r.needs_transcript).length;
    const look = el("div", "wk-looks");
    const lookLink = (h, ic, text, note) => {
      const a = anchor(h, "wk-look");
      a.append(icon(ic), el("span", "wk-look-text", text));
      if (note) a.append(el("span", "wk-look-note", note));
      look.append(a);
    };
    if (review) lookLink(browseHref("all", { show: ["review"] }), "warn", review + " flagged for a safety review", "Read the warning before installing anything");
    if (talk) lookLink(browseHref("post", { show: ["transcript"] }), "mic", talk + " videos need a transcript", "The useful part is spoken");
    for (const r of rows.filter((x) => x.group === "page").sort((a, b) => a.name.localeCompare(b.name))) {
      lookLink(href({ n: r.name }), "page", r.name.charAt(0).toUpperCase() + r.name.slice(1).replace(/-/g, " "), r.summary || "");
    }
    home.append(section("Worth a look", null, look));
  }

  // ------------------------------------------------------------------------------------------- one note
  const notes = new Map();        // id -> the note as the server sent it
  let noteShown = "";

  async function fetchNote(id) {
    if (notes.has(id)) return notes.get(id);
    const r = await fetch("/api/wiki/note?id=" + id, { cache: "no-store" });
    if (!r.ok) throw new Error(r.status === 404 ? "This note is no longer in the wiki." : "The note could not be read.");
    const n = await r.json();
    if (notes.size > 60) notes.delete(notes.keys().next().value);
    notes.set(id, n);
    return n;
  }

  function closeNote() {
    if (moves > 0 && history.length > 1) history.back();
    else go({ n: "" });
  }

  async function renderNote() {
    const pane = $("note");
    if (!route.n) { pane.hidden = true; noteShown = ""; return; }
    pane.hidden = false;
    const r = idx.byName.get(route.n);
    const key = route.n + "|" + idx.stamp;
    if (key === noteShown) return;
    noteShown = key;
    pane.replaceChildren(noteBar(r));
    pane.scrollTop = 0;
    if (!wide()) window.scrollTo(0, 0);
    if (!r) {
      pane.append(el("p", "wk-note-missing", "There is no note called “" + route.n + "” in the wiki (yet)."));
      return;
    }
    document.title = shown(r) + " · Wiki";
    const head = noteHead(r);
    pane.append(head);
    const body = el("div", "wk-note-body");
    body.append(el("p", "wk-loading-note", "Loading…"));
    pane.append(body);
    let n;
    try { n = await fetchNote(r.id); } catch (e) { body.replaceChildren(el("p", "sheet-error", e.message)); return; }
    if (noteShown !== key) return;
    body.replaceChildren();
    renderText(n.text, body);
    pane.append(...noteAfter(r, n));
    const obs = head.querySelector(".wk-obsidian");
    if (obs && idx.vault) {
      obs.href = "obsidian://open?vault=" + encodeURIComponent(idx.vault) + "&file=" + encodeURIComponent((n.folder ? n.folder + "/" : "") + n.name);
      obs.hidden = false;
    }
  }

  function noteBar(r) {
    const bar = el("div", "wk-note-bar");
    const split = wide() && route.v === "browse";        // beside the list: close it; on its own: go back
    const back = button("top-btn wk-note-close", null, () => split ? go({ n: "" }) : closeNote());
    back.append(icon(split ? "x" : "back"));
    back.setAttribute("aria-label", "Close the note");
    back.title = "Close (Esc)";
    const crumbs = el("nav", "wk-crumbs");
    crumbs.setAttribute("aria-label", "Where this note is");
    crumbs.append(anchor("#home", null, "Home"));
    if (r) {
      crumbs.append(el("span", "wk-crumb-sep", "›"), anchor(browseHref(r.group), null, TYPE[r.group].label));
      if (r.group === "post" && r.platform) crumbs.append(el("span", "wk-crumb-sep", "›"), anchor(browseHref("post", { platform: [r.platform] }), null, PLATFORMS[r.platform] || r.platform));
      if (r.group === "tool" && r.kind) crumbs.append(el("span", "wk-crumb-sep", "›"), anchor(browseHref("tool", { kind: [r.kind] }), null, KINDS[r.kind] || r.kind));
    }
    bar.append(back, crumbs);
    return bar;
  }

  function fact(dl, label, value, h) {
    if (value === undefined || value === null || value === "") return;
    const box = el("div", "wk-fact");
    box.append(el("dt", null, label));
    const dd = el("dd");
    if (h) dd.append(anchor(h, null, value)); else dd.textContent = value;
    box.append(dd);
    dl.append(box);
  }
  function extButton(url, text, primary) {
    if (!/^https?:\/\//i.test(url || "")) return null;
    const a = anchor(url, "btn" + (primary ? " primary" : ""));
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    a.append(el("span", null, text), icon("ext"));
    return a;
  }

  function noteHead(r) {
    const head = el("header", "wk-note-head");
    const kicker = el("div", "wk-card-top");
    kicker.append(card(r, { short: true }).querySelector(".wk-card-top").firstChild);
    head.append(kicker, el("h1", "wk-note-title", shown(r)));
    if (r.group === "post" && r.title && r.title !== r.name) head.append(el("p", "wk-note-file", r.name));
    if (r.summary) head.append(el("p", "wk-note-lead", r.summary));
    if (r.safety === "review") {
      const w = el("p", "wk-callout c-warning wk-note-warn");
      w.append(icon("warn"), el("span", null, "Flagged for a safety review: read the warning in the note before installing or running anything from it."));
      head.append(w);
    }
    const dl = el("dl", "wk-facts");
    const authorRow = r.author && idx.byName.get(r.author);
    if (r.group === "post") {
      fact(dl, "Author", r.author, authorRow ? href({ n: r.author }) : null);
      fact(dl, "Posted", day(r.posted));
      fact(dl, "Saved", day(r.saved) + ((r.saved_times || 0) > 1 ? " (" + r.saved_times + "×)" : ""));
      fact(dl, "Likes", full(r.likes));
      fact(dl, "Views", full(r.views));
      fact(dl, "Bookmarks", full(r.bookmarks));
      fact(dl, "Comments", full(r.comments ?? r.replies));
      fact(dl, "Reposts", full(r.reposts));
      if (r.duration_min) fact(dl, "Length", Math.round(r.duration_min) + " min");
      if (r.status && r.status !== "live") fact(dl, "Status", r.status);
    } else if (r.group === "tool") {
      fact(dl, "Kind", KINDS[r.kind] || r.kind);
      fact(dl, "Stars", full(r.stars));
      fact(dl, "Forks", full(r.forks));
      fact(dl, "Language", r.language);
      fact(dl, "License", r.license);
      fact(dl, "Created", day(r.created));
      fact(dl, "Last update", r.last_push ? ago(r.last_push) : "");
      if (r.archived) fact(dl, "Archived", "yes");
      if (r.saved_times) fact(dl, "Saved directly", r.saved_times + "×");
    } else if (r.group === "person") {
      fact(dl, "Platform", PLATFORMS[r.platform] || r.platform);
      fact(dl, "Handle", r.handle ? "@" + r.handle : "");
      fact(dl, "Name", r.full_name);
      fact(dl, "Followers", full(r.followers));
      fact(dl, "Saved posts", r.saved_posts);
    } else if (r.group === "topic") {
      fact(dl, "Posts", r.sources);
      fact(dl, "Tools", r.tools_count);
    }
    if (dl.childNodes.length) head.append(dl);
    // the ways on from here
    const acts = el("div", "wk-note-acts");
    const add = (x) => { if (x) acts.append(x); };
    if (r.group === "post") add(extButton(r.url, "Open the post", true));
    if (r.group === "tool") { add(extButton(r.url, r.repo ? "Open on GitHub" : "Open the site", true)); if (r.homepage && r.homepage !== r.url) add(extButton(r.homepage, "Homepage")); }
    if (r.group === "person") add(extButton(r.url, "Open the profile", true));
    if (r.group === "topic") {
      acts.append(anchor(browseHref("post", { topic: [r.name] }, "likes"), "btn primary", "Browse " + (r.sources || 0) + " posts"));
      acts.append(anchor(browseHref("tool", { topic: [r.name] }, "stars"), "btn", "Browse " + (r.tools_count || 0) + " tools"));
    }
    if (r.group === "tool") {
      const n = idx.rows.filter((x) => x.group === "post" && (x.tools || []).includes(r.name)).length;
      if (n) acts.append(anchor(browseHref("post", { uses: [r.name] }, "likes"), "btn", n + (n === 1 ? " post mentions it" : " posts mention it")));
    }
    if (r.group === "person") {
      const n = idx.rows.filter((x) => x.group === "post" && x.author === r.name).length;
      if (n) acts.append(anchor(browseHref("post", { author: [r.name] }, "saved"), "btn", n + (n === 1 ? " saved post" : " saved posts")));
    }
    const obs = el("a", "btn wk-obsidian", "Open in Obsidian");
    obs.title = "Open this note in the Obsidian app on this device";
    obs.hidden = true;                                   // until the note says where it is in the vault
    acts.append(obs);
    head.append(acts);
    // its topics and tools
    const tags = el("div", "wk-note-tags");
    for (const t of r.topics || []) tags.append(noteChip(t, "topic"));
    for (const t of (r.tools || []).slice(0, 12)) tags.append(noteChip(t, "tool"));
    if (tags.childNodes.length) head.append(tags);
    return head;
  }
  function noteChip(name, ic) {
    const r = idx.byName.get(name);
    const a = r ? anchor(href({ n: name }), "wk-chip") : el("span", "wk-chip missing");
    a.append(icon(ic), el("span", null, name));
    return a;
  }

  function noteAfter(r, n) {
    const out = [];
    const back = (n.back || []).map((id) => idx.byId.get(id)).filter(Boolean);
    if (back.length) {
      const s = el("section", "wk-note-more");
      s.append(el("h2", null, "Also linked from"));
      const ol = el("ol", "wk-results compact");
      ol.append(...back.slice(0, 30).map((x) => card(x, { short: true })));
      s.append(ol);
      out.push(s);
    }
    const topic = (r.topics || [])[0];
    if (topic && (r.group === "post" || r.group === "tool")) {
      const sortKey = r.group === "post" ? "likes" : "stars";
      const same = sortRows(idx.rows.filter((x) => x.group === r.group && x !== r && (x.topics || []).includes(topic)), r.group, sortKey, []).slice(0, 5);
      if (same.length) {
        const s = el("section", "wk-note-more");
        const h = el("div", "wk-block-head");
        h.append(el("h2", null, "More in " + topic), anchor(browseHref(r.group, { topic: [topic] }, sortKey), "wk-see-all", "See all"));
        const ol = el("ol", "wk-results compact");
        ol.append(...same.map((x) => card(x, { short: true })));
        s.append(h, ol);
        out.push(s);
      }
    }
    return out;
  }

  // ------------------------------------------------------------------------------------------- Markdown -> elements
  const GENERATED = /^%%\s*generated by tools\/wiki\.py.*%%\s*$/m;
  function renderText(text, into) {
    let body = text;
    if (body.startsWith("---\n")) {
      const end = body.indexOf("\n---\n", 3);
      body = end >= 0 ? body.slice(end + 5) : body.endsWith("\n---") ? "" : body;
    }
    const m = GENERATED.exec(body);
    const mine = m ? body.slice(0, m.index) : body;
    const made = m ? body.slice(m.index + m[0].length) : "";
    blocks(mine.replace(/%%[\s\S]*?%%/g, "").split("\n"), into);
    if (made.trim()) {
      const g = el("div", "wk-generated");
      blocks(made.replace(/%%[\s\S]*?%%/g, "").split("\n"), g);
      into.append(g);
    }
  }

  const LIST = /^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$/;
  const TABLE_RULE = /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/;
  function blocks(lines, parent) {
    let para = [];
    const flush = () => {
      if (!para.length) return;
      const p = el("p");
      para.forEach((line, k) => { if (k) p.append(el("br")); inline(line.trim(), p); });
      parent.append(p);
      para = [];
    };
    let i = 0;
    while (i < lines.length) {
      const line = lines[i];
      let m;
      if (!line.trim()) { flush(); i++; continue; }
      if ((m = /^\s{0,3}(`{3,}|~{3,})/.exec(line))) {
        flush();
        const fence = m[1], code = [];
        i++;
        while (i < lines.length && !lines[i].trimStart().startsWith(fence)) code.push(lines[i++]);
        i++;
        const pre = el("pre", "wk-code");
        pre.append(el("code", null, code.join("\n")));
        parent.append(pre);
        continue;
      }
      if ((m = /^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$/.exec(line))) {
        flush();
        const h = el("h" + Math.min(4, Math.max(2, m[1].length)));
        inline(m[2], h);
        parent.append(h);
        i++;
        continue;
      }
      if (/^\s{0,3}([-*_])(\s*\1){2,}\s*$/.test(line)) { flush(); parent.append(el("hr")); i++; continue; }
      if (/^\s{0,3}>/.test(line)) {
        flush();
        const q = [];
        while (i < lines.length && /^\s{0,3}>/.test(lines[i])) q.push(lines[i++].replace(/^\s{0,3}> ?/, ""));
        quote(q, parent);
        continue;
      }
      if (line.includes("|") && i + 1 < lines.length && lines[i + 1].includes("-") && TABLE_RULE.test(lines[i + 1])) {
        flush();
        i = table(lines, i, parent);
        continue;
      }
      if (LIST.test(line)) { flush(); i = list(lines, i, parent); continue; }
      para.push(line);
      i++;
    }
    flush();
  }

  function quote(lines, parent) {
    const c = /^\[!([A-Za-z-]+)\]([+-]?)\s*(.*)$/.exec(lines[0] || "");
    if (!c) {
      const bq = el("blockquote");
      blocks(lines, bq);
      parent.append(bq);
      return;
    }
    const kind = c[1].toLowerCase();
    const box = el("div", "wk-callout c-" + kind);
    const title = el("p", "wk-callout-title");
    if (/warn|caution|attention|danger|error|bug/.test(kind)) title.append(icon("warn"));
    inline(c[3] || kind.charAt(0).toUpperCase() + kind.slice(1), title);
    box.append(title);
    blocks(lines.slice(1), box);
    parent.append(box);
  }

  function cells(line) {
    let s = line.trim();
    if (s.startsWith("|")) s = s.slice(1);
    if (s.endsWith("|") && !s.endsWith("\\|")) s = s.slice(0, -1);
    return s.split(/(?<!\\)\|/).map((c) => c.trim().replace(/\\\|/g, "|"));
  }
  function table(lines, i, parent) {
    const wrap = el("div", "wk-table");
    const t = el("table");
    const head = el("tr");
    for (const c of cells(lines[i])) { const th = el("th"); inline(c, th); head.append(th); }
    const thead = el("thead");
    thead.append(head);
    const tbody = el("tbody");
    i += 2;
    while (i < lines.length && lines[i].includes("|") && lines[i].trim()) {
      const tr = el("tr");
      for (const c of cells(lines[i])) { const td = el("td"); inline(c, td); tr.append(td); }
      tbody.append(tr);
      i++;
    }
    t.append(thead, tbody);
    wrap.append(t);
    parent.append(wrap);
    return i;
  }

  function list(lines, i, parent) {
    const stack = [];               // [{ indent, el, li }]
    while (i < lines.length) {
      const line = lines[i];
      const m = LIST.exec(line);
      if (!m) {
        if (!line.trim()) {
          let j = i + 1;
          while (j < lines.length && !lines[j].trim()) j++;
          if (j < lines.length && LIST.test(lines[j]) && /^\s/.test(lines[j])) { i = j; continue; }
          break;
        }
        if (/^\s{2,}\S/.test(line) && stack.length && stack[stack.length - 1].li) {
          inline(" " + line.trim(), stack[stack.length - 1].li);
          i++;
          continue;
        }
        break;
      }
      const indent = m[1].replace(/\t/g, "    ").length;
      const ordered = /\d/.test(m[2]);
      while (stack.length && indent < stack[stack.length - 1].indent) stack.pop();
      let top = stack[stack.length - 1];
      if (!top || indent > top.indent) {
        const host = top && top.li ? top.li : parent;
        const l = el(ordered ? "ol" : "ul", "wk-list");
        if (ordered && parseInt(m[2], 10) !== 1) l.start = parseInt(m[2], 10);
        host.append(l);
        top = { indent, el: l, li: null };
        stack.push(top);
      }
      const li = el("li");
      let text = m[3];
      const task = /^\[([ xX])\]\s+(.*)$/.exec(text);
      if (task) { li.className = "task" + (task[1] === " " ? "" : " done"); text = task[2]; }
      inline(text, li);
      top.el.append(li);
      top.li = li;
      i++;
    }
    return i;
  }

  const INLINE = new RegExp([
    /\\([\\`*_{}[\]()#+\-.!~=|<>"$])/.source,                                                 // 1: an escaped character
    /(`+)([^`]|[^`][\s\S]*?[^`])\2(?!`)/.source,                                              // 2, 3: code
    /!?\[\[([^[\]\n]+?)\]\]/.source,                                                         // 4: [[note|label]]
    /!?\[([^[\]\n]*(?:\[[^[\]\n]*\][^[\]\n]*)*)\]\(\s*<?([^\s<>()]*(?:\([^\s<>()]*\)[^\s<>()]*)*)>?(?:\s+"[^"\n]*")?\s*\)/.source, // 5, 6: [text](url)
    /<(https?:\/\/[^\s<>]+)>/.source,                                                         // 7: <url>
    /(https?:\/\/(?:[^\s<>()"`]|\([^\s<>()]*\))+)/.source,                                     // 8: a bare address
    /\*\*(?=\S)([\s\S]*?\S)\*\*/.source,                                                       // 9: bold
    /(?<![\w])__(?=\S)([\s\S]*?\S)__(?![\w])/.source,                                         // 10: bold
    /~~(?=\S)([\s\S]*?\S)~~/.source,                                                           // 11: struck out
    /==(?=\S)([\s\S]*?\S)==/.source,                                                           // 12: highlighted
    /\*(?=[^\s*])([\s\S]*?[^\s*])\*(?!\*)/.source,                                             // 13: italic
    /(?<![\w])_(?=[^\s_])([\s\S]*?[^\s_])_(?![\w])/.source,                                   // 14: italic
  ].join("|"), "g");

  function inline(text, parent, noLinks) {
    let last = 0;
    for (const m of text.matchAll(INLINE)) {
      if (m.index < last) continue;
      if (m.index > last) parent.append(text.slice(last, m.index));
      last = m.index + m[0].length;
      if (m[1] !== undefined) parent.append(m[1]);
      else if (m[3] !== undefined) parent.append(el("code", null, m[3]));
      else if (m[4] !== undefined) parent.append(noLinks ? document.createTextNode(wikiLabel(m[4])) : wikilink(m[4]));
      else if (m[5] !== undefined) parent.append(mdLink(m[5], m[6], noLinks));
      else if (m[7] !== undefined) parent.append(noLinks ? document.createTextNode(m[7]) : ext(m[7], m[7]));
      else if (m[8] !== undefined) {
        let u = m[8];
        const trail = /[.,;:!?'*_~]+$/.exec(u);
        if (trail) { u = u.slice(0, -trail[0].length); last -= trail[0].length; }
        parent.append(noLinks ? document.createTextNode(u) : ext(u, u));
      } else {
        const tag = m[9] !== undefined || m[10] !== undefined ? "strong" : m[11] !== undefined ? "s" : m[12] !== undefined ? "mark" : "em";
        const inner = m[9] ?? m[10] ?? m[11] ?? m[12] ?? m[13] ?? m[14];
        const e = el(tag);
        inline(inner, e, noLinks);
        parent.append(e);
      }
    }
    if (last < text.length) parent.append(text.slice(last));
  }
  function ext(url, label) {
    if (!/^https?:\/\//i.test(url)) return document.createTextNode(label);
    const a = el("a", "wk-ext");
    a.href = url;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    if (typeof label === "string") a.textContent = label.length > 90 && label === url ? label.slice(0, 88) + "…" : label;
    return a;
  }
  function mdLink(label, url, noLinks) {
    if (noLinks) { const s = el("span"); inline(label, s, true); return s; }
    let target = url || "";
    try { target = decodeURIComponent(target); } catch (e) { /* taken as written */ }
    target = target.replace(/\.md$/, "");
    const r = idx.byName.get(target) || idx.byName.get(target.split("/").pop());
    let a;
    if (r) a = anchor(href({ n: r.name }), "wk-wl");
    else if (/^https?:\/\//i.test(url)) a = ext(url, null);
    else a = el("span", "wk-missing");
    inline(label, a, true);
    return a;
  }
  function wikiParts(inner) {
    const s = inner.replace(/\\\|/g, "|");
    const bar = s.indexOf("|");
    let target = (bar >= 0 ? s.slice(0, bar) : s).trim();
    const label = bar >= 0 ? s.slice(bar + 1).trim() : "";
    const hash = target.indexOf("#");
    if (hash >= 0) target = target.slice(0, hash).trim();
    return [target, label || target];
  }
  const wikiLabel = (inner) => wikiParts(inner)[1];
  function wikilink(inner) {
    const [target, label] = wikiParts(inner);
    const base = /^(?:views\/)?([\w-]+)\.base$/.exec(target);
    if (base && BASES[base[1]]) return anchor(hashOf(Object.assign({ q: "", n: "" }, BASES[base[1]])), "wk-wl", label.replace(/\.base$/, ""));
    const r = idx.byName.get(target) || idx.byName.get(target.replace(/\.md$/, ""));
    if (!r) { const s = el("span", "wk-missing", label); s.title = "Not in the wiki yet"; return s; }
    // A post's file name is its date, author and title: the title alone reads better in running text.
    const text = label === target && r.group === "post" && r.title ? r.title : label;
    const a = anchor(href({ n: r.name }), "wk-wl", text);
    a.title = r.name + (r.summary ? "\n" + r.summary : "");
    return a;
  }

  // ------------------------------------------------------------------------------------------- the terminal service
  // One request, as the main page makes them: a WebSocket to /tty with the words in the address. --wiki-add takes
  // the links over the same connection once the script says it is ready, since they are too long for the address.
  function terminalService(args, lines, waitMs) {
    return new Promise((resolve) => {
      let said = "", sent = !lines, settled = false, ws = null, opened = false;
      const dec = new TextDecoder();
      const finish = (ok, text) => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        try { if (ws) ws.close(); } catch (e) { /* already closed */ }
        resolve({ ok, text });
      };
      const timer = setTimeout(() => finish(false, "The terminal service did not answer."), waitMs || 15000);
      try {
        const query = args.map((a) => "arg=" + encodeURIComponent(a)).join("&");
        ws = new WebSocket((location.protocol === "https:" ? "wss://" : "ws://") + location.host + "/tty/ws?" + query, ["tty"]);
      } catch (e) { finish(false, "This browser could not reach the terminal service."); return; }
      ws.binaryType = "arraybuffer";
      ws.onopen = () => { opened = true; ws.send(new TextEncoder().encode(JSON.stringify({ AuthToken: "", columns: 200, rows: 24 }))); };
      ws.onmessage = (ev) => {
        const data = new Uint8Array(ev.data);
        if (data[0] !== 48) return;                 // "0" marks what the script printed
        said += dec.decode(data.subarray(1), { stream: true });
        if (!sent && /(?:^|\n)LAM-READY\r?\n/.test(said)) {
          sent = true;
          ws.send(new TextEncoder().encode("0" + lines.join("\n") + "\n\n"));
        }
        const line = /(?:^|\n)LAM-(OK|ERROR) ([^\r\n]*)\r?\n/.exec(said);
        if (line) finish(line[1] === "OK", line[2]);
      };
      // Reached, then closed without a word: the service is running, and what was asked may have been done all the same.
      ws.onclose = () => finish(false, opened ? "The terminal service closed without an answer. Check before you try again: it may have been done."
        : "The terminal service is not answering. Is it running?");
    });
  }
  function rightsProblem() {
    if (me.type === 200) return "";
    if (me.type === 401) return "Enter the access code on the Agents Manager page first, then come back.";
    if (me.type === 403) return "Links can be added only on the PC itself (terminal_type is \"local\" in the settings).";
    return "Adding links needs the terminal service, which is switched off (terminal_type in the settings).";
  }

  // ------------------------------------------------------------------------------------------- adding links
  const MAX_LINKS = 50;
  const MAX_LINE = 600;
  let addBusy = false;

  // The pasted text -> [{ line (what is sent), url, known (the note it is already in) }] and the lines that are no link.
  function readLinks(text) {
    const out = [], bad = [];
    for (let raw of text.split(/\r?\n/)) {
      raw = raw.replace(/[\u0000-\u001f\u007f]/g, " ").trim();
      if (!raw) continue;
      const m = /https?:\/\/\S+/i.exec(raw);
      if (!m) { bad.push(raw); continue; }
      const url = m[0];
      const note = (raw.slice(0, m.index) + " " + raw.slice(m.index + url.length)).replace(/\s+/g, " ").trim();
      let line = note ? url + " " + note : url;
      const bytes = new TextEncoder();
      while (bytes.encode(line).length > MAX_LINE) line = line.slice(0, -1);
      out.push({ line, url, known: idx ? idx.byUrl.get(urlKey(url.replace(/[.,;:!?)\]}>'"…]+$/, ""))) : null });
    }
    return { links: out, bad };
  }
  function checkAdd() {
    const { links, bad } = readLinks($("add-text").value);
    const ul = $("add-check");
    ul.replaceChildren();
    for (const l of links.slice(0, MAX_LINKS)) {
      const li = el("li", l.known ? "known" : "");
      let host = l.url;
      try { host = new URL(l.url).hostname.replace(/^www\./, ""); } catch (e) { /* shown as typed */ }
      li.append(el("span", "wk-add-host", host));
      if (l.known) {
        const a = anchor(href({ n: l.known.name }), null, "already in the wiki: " + shown(l.known));
        a.addEventListener("click", () => $("add-sheet").close());
        li.append(a);
      } else li.append(el("span", "wk-add-new", "new"));
      ul.append(li);
    }
    for (const b of bad.slice(0, 5)) ul.append(el("li", "bad", "No link on this line: " + (b.length > 60 ? b.slice(0, 58) + "…" : b)));
    const err = $("add-error");
    const problem = rightsProblem() || (links.length > MAX_LINKS ? "At most " + MAX_LINKS + " links at a time." : "");
    err.hidden = !problem;
    err.textContent = problem;
    const btn = $("add-go");
    btn.disabled = addBusy || !links.length || !!problem;
    btn.textContent = addBusy ? "Adding…" : links.length > 1 ? "Add " + links.length + " links" : "Add link";
    return links;
  }
  function openAdd() {
    $("add-said").hidden = true;
    checkAdd();
    if (!$("add-sheet").open) $("add-sheet").showModal();
    $("add-text").focus();
  }
  async function submitAdd(e) {
    e.preventDefault();
    const links = checkAdd();
    if (!links.length || addBusy || rightsProblem()) return;
    addBusy = true;
    checkAdd();
    const got = await terminalService(["--wiki-add"], links.map((l) => l.line), 20000);
    addBusy = false;
    const said = $("add-said");
    said.hidden = false;
    said.className = "keep-said" + (got.ok ? "" : " bad");
    said.textContent = got.text;
    if (got.ok) $("add-text").value = "";
    checkAdd();
    pollStatus(true);
  }

  // ------------------------------------------------------------------------------------------- the ingest
  const RUN_WORDS = { running: "Processing links", waiting: "Waiting to start", ok: "Done", fail: "Did not finish",
                      interrupted: "Stopped before it finished", done: "Done", never: "" };
  let statusTimer = 0;
  let lastRunState = "";

  function runCard() {
    const box = el("section", "wk-runcard");
    if (!status) return box;
    const run = status.run || { state: "never" };
    const waiting = (status.inbox || []).reduce((n, f) => n + (f.count || 0), 0);
    const head = el("div", "wk-runcard-head");
    const dot = el("span", "wk-run-dot s-" + run.state);
    let text;
    if (run.state === "running") text = "Processing " + (run.links || "the") + " new link" + (run.links === 1 ? "" : "s") + "…";
    else if (run.state === "waiting") text = "Links waiting: a Claude session is busy in the wiki's project, processing starts when it is done.";
    else if (waiting) text = waiting + (waiting === 1 ? " link is" : " links are") + " waiting to be processed.";
    else if (run.state === "fail" || run.state === "interrupted") text = "The last run " + (run.state === "fail" ? "did not finish" : "was stopped") + " (" + since(run.ended || run.started) + ").";
    else if (run.state === "ok" || run.state === "done") text = "Last links processed " + since(run.ended) + ".";
    else text = "Add links you save on your phone or computer. Claude summarises each one into the wiki.";
    head.append(dot, el("span", "wk-runcard-text", text));
    const acts = el("div", "wk-runcard-acts");
    acts.append(button("btn primary small", "Add links", openAdd));
    if (run.state !== "never" || waiting) acts.append(button("btn small", "Details", openRun));
    box.append(head, acts);
    return box;
  }

  function renderPill() {
    const pill = $("run-pill");
    const run = (status && status.run) || { state: "never" };
    const waiting = status ? (status.inbox || []).reduce((n, f) => n + (f.count || 0), 0) : 0;
    let text = "";
    if (run.state === "running") text = "Processing…";
    else if (run.state === "waiting") text = "Waiting to process";
    else if (waiting) text = waiting + " waiting";
    else if ((run.state === "fail" || run.state === "interrupted") && Date.now() / 1000 - (run.ended || run.started) < 86400) text = "Last run failed";
    pill.hidden = !text;
    pill.replaceChildren(el("span", "wk-run-dot s-" + (waiting && run.state !== "running" && run.state !== "waiting" ? "waiting" : run.state)), el("span", null, text));
  }

  function openRun() { renderRun(); if (!$("run-sheet").open) $("run-sheet").showModal(); if ($("run-log-fold").open) loadLog(true); }
  function renderRun() {
    const body = $("run-body");
    body.replaceChildren();
    if (!status) return;
    const run = status.run || { state: "never" };
    const head = el("p", "wk-run-head");
    head.append(el("span", "wk-run-dot s-" + run.state), el("strong", null, RUN_WORDS[run.state] || "Nothing processed from here yet"));
    if (run.started) head.append(el("span", "muted", " · started " + since(run.started) + (run.ended ? ", ended " + since(run.ended) : "")));
    body.append(head);
    if (run.note) body.append(el("p", "sheet-text", run.note));
    const inbox = status.inbox || [];
    if (inbox.length) {
      body.append(el("h3", null, "Waiting in the inbox"));
      const ul = el("ul", "wk-inbox");
      for (const f of inbox) for (const u of f.links || []) ul.append(el("li", null, u));
      body.append(ul);
    }
    if (status.unwritten) body.append(el("p", "sheet-text", status.unwritten + (status.unwritten === 1 ? " note is" : " notes are") + " still waiting for Claude's text."));
    if (run.report) {
      body.append(el("h3", null, "Claude's report"));
      body.append(el("pre", "wk-report", run.report));
    }
    const idle = run.state !== "running" && run.state !== "waiting";
    $("run-now").hidden = !(idle && me.type === 200 && (inbox.length || status.unwritten || run.state === "fail" || run.state === "interrupted"));
  }

  let logRun = "", logNext = null, logTimer = 0;
  async function loadLog(fromStart) {
    clearTimeout(logTimer);
    if (!$("run-sheet").open || !$("run-log-fold").open) return;
    const pre = $("run-log");
    if (fromStart) { logNext = null; logRun = ""; }
    try {
      const r = await fetch("/api/wiki/log?run=" + enc(logRun) + (logNext !== null ? "&after=" + logNext : ""), { cache: "no-store" });
      if (r.ok) {
        const c = await r.json();
        if (c.reset || c.run !== logRun) pre.textContent = "";
        pre.textContent += c.text;
        logRun = c.run;
        logNext = c.next;
        pre.scrollTop = pre.scrollHeight;
      }
    } catch (e) { /* try again below */ }
    const live = status && status.run && (status.run.state === "running" || status.run.state === "waiting");
    if (live) logTimer = setTimeout(() => loadLog(false), 2000);
  }

  async function pollStatus(now) {
    clearTimeout(statusTimer);
    if (!now && document.hidden) { statusTimer = setTimeout(() => pollStatus(false), 5000); return; }
    try {
      const r = await fetch("/api/wiki/status", { cache: "no-store" });
      if (r.ok) status = await r.json();
    } catch (e) { /* keep the last answer */ }
    const state = status && status.run ? status.run.state : "";
    const live = state === "running" || state === "waiting";
    if (lastRunState && lastRunState !== state && !live) {
      try { if (await loadIndex()) onRoute(); } catch (e) { /* the old list stays */ }
    }
    if (lastRunState !== state && $("run-log-fold").open) loadLog(false);
    lastRunState = state;
    renderPill();
    if (route.v === "home" && idx) renderHome();
    if ($("run-sheet").open) renderRun();
    statusTimer = setTimeout(() => pollStatus(false), live ? 3000 : 20000);
  }
  async function startRun() {
    $("run-now").disabled = true;
    const got = await terminalService(["--wiki-ingest"], null, 10000);
    $("run-now").disabled = false;
    const err = $("run-error");
    err.hidden = got.ok;
    err.textContent = got.ok ? "" : got.text;
    pollStatus(true);
  }

  // ------------------------------------------------------------------------------------------- the page
  const wide = () => matchMedia("(min-width: 1100px)").matches;
  let lastListKey = "";

  function onRoute() {
    const before = route;
    route = parseHash();
    const b = document.body.classList;
    b.toggle("wk-v-home", route.v === "home");
    b.toggle("wk-v-browse", route.v === "browse");
    b.toggle("wk-has-note", !!route.n);
    const q = $("q");
    if (document.activeElement !== q && q.value !== route.q) q.value = route.q;
    renderSections();
    if (!idx) return;
    // the list's place on narrow screens, where a note covers it
    const listAddr = hashOf(withRoute({ n: "" }));
    if (!wide() && !before.n && route.n) scrollAt.set(lastListKey, window.scrollY);
    $("home").hidden = route.v !== "home";
    $("browse").hidden = route.v !== "browse";
    if (route.v === "home") renderHome(); else renderBrowse();
    renderNote();
    if (!route.n) {
      document.title = (route.v === "browse" ? (route.q ? "“" + route.q + "” · " : TYPE[route.t].label + " · ") : "") + "Wiki";
      if (before.n && !wide()) { const y = scrollAt.get(listAddr) || 0; requestAnimationFrame(() => window.scrollTo(0, y)); }
      else if (listAddr !== lastListKey && before.v === route.v && route.v === "browse" && before.t !== route.t) window.scrollTo(0, 0);
    }
    lastListKey = listAddr;
  }

  function banner(text, retry) {
    const b = $("banner");
    b.hidden = !text;
    b.replaceChildren();
    if (!text) return;
    b.append(el("span", null, text));
    if (retry) b.append(button("btn small", "Try again", retry));
  }

  async function start() {
    window.addEventListener("hashchange", onRoute);
    window.addEventListener("popstate", onRoute);
    // searching
    let typing = 0;
    $("q").addEventListener("input", () => {
      clearTimeout(typing);
      typing = setTimeout(() => {
        const q = $("q").value.slice(0, 80);
        if (route.v !== "browse") go({ v: "browse", t: "all", q, sort: "", n: "", f: {} });
        else go({ q, sort: route.sort === "match" ? "" : route.sort }, true);
      }, 120);
    });
    $("search-form").addEventListener("submit", (e) => { e.preventDefault(); $("q").blur(); });
    $("sort").addEventListener("change", () => go({ sort: $("sort").value }, true));
    $("more").addEventListener("click", showMore);
    if ("IntersectionObserver" in window) {
      new IntersectionObserver((seen) => { if (seen.some((x) => x.isIntersecting) && !$("more").hidden) showMore(); }, { rootMargin: "400px" }).observe($("more"));
    }
    document.addEventListener("keydown", (e) => {
      const typingIn = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement && document.activeElement.tagName);
      if (e.key === "/" && !typingIn && !document.querySelector("dialog[open]")) { e.preventDefault(); $("q").focus(); $("q").select(); }
      else if (e.key === "Escape" && !document.querySelector("dialog[open]")) {
        if (typingIn && $("q").value) { $("q").value = ""; go({ q: "" }, true); }
        else if (route.n) { if (wide() && route.v === "browse") go({ n: "" }); else closeNote(); }
      }
    });
    // filters on a phone
    $("filter-btn").addEventListener("click", () => { renderFacets($("facets-sheet")); $("filter-sheet").showModal(); });
    for (const id of ["filter-close", "filter-done"]) $(id).addEventListener("click", () => $("filter-sheet").close());
    $("filter-clear").addEventListener("click", () => { go({ f: {} }, true); renderFacets($("facets-sheet")); });
    // adding links, and the ingest
    $("add-btn").addEventListener("click", openAdd);
    $("dock-add").addEventListener("click", openAdd);
    $("add-text").addEventListener("input", checkAdd);
    $("add-form").addEventListener("submit", submitAdd);
    for (const id of ["add-cancel", "add-close"]) $(id).addEventListener("click", () => $("add-sheet").close());
    $("run-pill").addEventListener("click", openRun);
    for (const id of ["run-close", "run-done"]) $(id).addEventListener("click", () => $("run-sheet").close());
    $("run-now").addEventListener("click", startRun);
    $("run-log-fold").addEventListener("toggle", () => loadLog(true));
    for (const d of document.querySelectorAll("dialog")) {
      d.addEventListener("click", (e) => {               // a tap outside closes it
        if (e.target !== d) return;
        const b = d.getBoundingClientRect();
        if (e.clientX < b.left || e.clientX > b.right || e.clientY < b.top || e.clientY > b.bottom) d.close();
      });
    }
    document.addEventListener("visibilitychange", () => { if (!document.hidden) { pollStatus(true); refresh(); } });
    matchMedia("(min-width: 1100px)").addEventListener("change", () => { noteShown = ""; onRoute(); });

    onRoute();
    fetch("/api/me", { cache: "no-store" }).then((r) => r.ok ? r.json() : null).then((m) => { if (m) me = m; }).catch(() => {});
    await refresh();
    document.body.classList.remove("wk-loading");
    pollStatus(true);
    setInterval(() => { if (!document.hidden) refresh(); }, 60000);
    // The tab's icon says who is waiting and how the PC is, here as on every page (tab.js): one quiet look
    // every 15 s, which does not count as someone watching the dashboard.
    const tabLook = async () => {
      if (!window.lamIcon) return;
      try {
        const r = await fetch("/api/snapshot?peek=1", window.lamAsk());
        // Updated while this page was open (fresh.js): loaded again once it is out of sight, so no reading
        // place and no half-written link is lost.
        if (window.lamOld(r) && document.hidden) { location.reload(); return; }
        window.lamIcon(r.ok ? await r.json() : null);
      } catch (e) { window.lamIcon(null); }
    };
    tabLook();
    setInterval(tabLook, 15000);
  }
  async function refresh() {
    try {
      if (await loadIndex()) onRoute();
      banner("");
    } catch (e) {
      banner(e.message || "The wiki could not be read.", refresh);
    }
  }

  start();
})();
