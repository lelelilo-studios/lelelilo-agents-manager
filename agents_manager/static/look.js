"use strict";
// Applies this device's chosen look before the page is drawn, so it never flashes the other one.
// "glass" is frosted panels over still light; "simple" is the same page made flat, which costs the least to draw.
// The choice is made in Settings on the page and kept on this device only.
//
// A device that never chose: one that is new to the app starts in Glass. One that has used the app before (it
// remembers something else of it) was being shown Simple, the only default until now, and keeps that: nobody's
// page changes weight under them. Either way the answer is written down, so it is not worked out again.
(() => {
  let look = "glass";
  try {
    const chosen = localStorage.getItem("lam-look");
    if (chosen === "simple" || chosen === "glass") look = chosen;
    else {
      const before = ["lam-seen", "lam-term-font", "lam-term-keys", "lam-view-font", "lam-past-open", "lam-tabs"];
      if (before.some((key) => localStorage.getItem(key) !== null)) look = "simple";
      localStorage.setItem("lam-look", look);
    }
  } catch (e) { /* private mode: the default */ }
  document.documentElement.dataset.look = look;
})();
