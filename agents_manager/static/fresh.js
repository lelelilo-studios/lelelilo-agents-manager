"use strict";
// An open page follows the app's updates by itself.
//
// Every answer to a page's regular question (/api/snapshot) carries the build: a mark of the code the server is
// serving (X-Build). A page keeps the first one it sees, which is the code it was loaded with. When a later
// answer carries another, the app was updated while this page stayed open, and the page loads itself again at
// a quiet moment (each page says what quiet means for it), so nobody goes on using an old page against newer
// code. Sending X-Build with the question is how the server tells such a page from one loaded before this
// existed (httpd.py, page_from_before).
(() => {
  let mine = "";
  // What to pass to fetch() for the regular question.
  window.lamAsk = () => ({ cache: "no-store", headers: { "X-Build": mine || "new" } });
  // Is this page older than the code that sent this answer?
  window.lamOld = (answer) => {
    let now = "";
    try { now = (answer && answer.headers.get("X-Build")) || ""; } catch (e) { /* no headers to read */ }
    if (!now) return false;
    if (!mine) mine = now;
    return now !== mine;
  };
})();
