"use strict";
// The browser tab's icon, the same on every page: the app's mark, with a gold dot top right while an agent is
// waiting for you, and a mark bottom right for the PC (amber triangle: needs attention, red dot: critical, grey dot:
// no data). The server draws it from one template (/icon.svg); this only says which one. The mark in a page's
// header (an <img class="brand-mark">) carries the same marks. Pass the monitor's snapshot, or null for "no data".
window.lamIcon = (snap) => {
  const level = snap && snap.health && /^(ok|warn|crit)$/.test(snap.health.level) ? snap.health.level : "none";
  const waiting = snap && snap.agent_counts && snap.agent_counts.waiting > 0 ? 1 : 0;
  const href = "/icon.svg?pc=" + level + "&w=" + waiting;
  for (const e of document.querySelectorAll('link[rel="icon"], img.brand-mark')) {
    const attr = e.tagName === "IMG" ? "src" : "href";
    if (e.getAttribute(attr) !== href) e.setAttribute(attr, href);
  }
  return href;
};
