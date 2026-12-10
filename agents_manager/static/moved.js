"use strict";
// This app was called PC Health, and what a device remembers (its look, its text sizes, whether the keys show, the
// order of its tabs...) was saved under names beginning "pch-". They are copied to the new names once, the first
// time a page of the renamed app opens on that device. The old ones are left as they are: nothing is deleted.
(() => {
  try {
    if (localStorage.getItem("lam-moved")) return;
    for (const key of ["look", "term-font", "term-keys", "view-font", "seen", "past-open", "tabs"]) {
      const before = localStorage.getItem("pch-" + key);
      if (before !== null && localStorage.getItem("lam-" + key) === null) localStorage.setItem("lam-" + key, before);
    }
    localStorage.setItem("lam-moved", "1");
  } catch (e) { /* private mode: nothing is remembered there anyway */ }
})();
