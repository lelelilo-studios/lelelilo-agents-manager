"""Lelelilo HQ: the agents on this PC, for the office the HQ page draws.

HQ is its own project: an isometric office where each agent is drawn as a pillow character at work. It is served
from here, at /hq/, so its page can read /api/hq from the same place: what each agent on this PC is doing, in a few
words, as the dashboard lists them. Agents in the company's folder (`hq_root`) work in its departments (its
sub-folders); the others work there too. Nothing an agent read or wrote is taken: only what the dashboard shows
already (its state, the programs it is running, what its sub-agents were asked) and the names of the tools it calls.
"""

import json
import os
import re
from datetime import datetime

from . import procfs
from .agents_claude import clean

# How much of the end of a session's transcript is read for the tool it is calling.
TAIL = 64 * 1024
_TOOL = re.compile(r"^[A-Za-z0-9_.:-]{1,48}$")

# The HQ page's own rules: its styles and its starting script are written into the page, and its game is
# WebAssembly, compiled in the browser. Everything is still only ever loaded from here.
CSP = (b"Content-Security-Policy: default-src 'self'; script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval'; "
       b"style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'\r\n")

# What the HQ build is made of, by the end of a file's name (its sounds and music are WebM, in sounds/).
TYPES = {
    ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".wasm": "application/wasm",
    ".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".webmanifest": "application/manifest+json",
    ".woff2": "font/woff2", ".txt": "text/plain; charset=utf-8", ".webm": "audio/webm",
}
_NAME = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9._-]{0,63}$")
MAX_FILE = 8 << 20


def _when(stamp):
    """A transcript's ISO time -> epoch seconds (0 if it is not one)."""
    if not isinstance(stamp, str):
        return 0
    try:
        return int(datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp())
    except ValueError:
        return 0


def last_tools(raw, whole=True):
    """The end of a session's transcript -> (the tool it is waiting on or "", the last tool it called or "",
    when it called that (epoch seconds, or 0)).

    `whole` says whether `raw` starts at the start of the file; if not, its first line is a piece of one. A tool
    is being waited on while no answer (a "user" record) has come after the call.
    """
    lines = raw.split(b"\n")
    if not whole:
        lines = lines[1:]
    answered = False
    for line in reversed(lines):
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if not isinstance(rec, dict) or rec.get("type") not in ("assistant", "user"):
            continue
        if rec["type"] == "user":
            answered = True
            continue
        msg = rec.get("message") if isinstance(rec.get("message"), dict) else {}
        content = msg.get("content")
        used = [b.get("name") for b in content if isinstance(b, dict) and b.get("type") == "tool_use"] \
            if isinstance(content, list) else []
        if not used:
            continue                     # words, not a call: look further back for the last call
        name = str(used[-1])
        if not _TOOL.match(name):
            return "", "", 0
        return ("" if answered else name), name, _when(rec.get("timestamp"))
    return "", "", 0


def main_tool(path, cache):
    """What the session with this transcript is calling: {"now", "last", "at"}, read from the end of the file
    only when it has changed (`cache` is a dict kept between calls)."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    mark = (st.st_size, st.st_mtime_ns)
    hit = cache.get(path)
    if hit is None or hit[0] != mark:
        got = procfs.read_tail(path, TAIL)
        if got is None:
            return None
        now, last, at = last_tools(got[0], got[1] <= TAIL)
        if len(cache) > 200:
            cache.clear()
        hit = cache[path] = (mark, {"now": now, "last": last, "at": at})
    return hit[1]


def payload(agents, root, now):
    """The /api/hq answer: every agent of the snapshot, each in a few words, with where it works (its folder as the
    dashboard shows it, home written ~) and the company's folder `root`."""
    root = root.rstrip("/")
    out = []
    for a in agents:
        folder = a.get("folder") or ""
        tool = a.get("tool") or {}
        out.append({
            "id": a.get("id"), "kind": a.get("kind"), "parent": a.get("parent"),
            "title": clean(a.get("title") or "", 80), "folder": clean(folder, 120),
            "state": a.get("state"), "text": clean(a.get("state_text") or "", 80), "since": a.get("state_since"),
            "tool": tool.get("now", ""), "last": tool.get("last", ""), "at": tool.get("at", 0),
            "doing": [clean(d.get("name") or "", 24) for d in a.get("doing") or () if d.get("name")][:4],
            "subagents": [{"id": s.get("id"), "kind": s.get("kind"), "what": s.get("what"), "doing": s.get("doing")}
                          for s in (a.get("subagents") or ())[:6]],
        })
    return json.dumps({"v": 2, "now": int(now), "root": root, "agents": out}, separators=(",", ":")).encode()


def web_file(web_dir, path):
    """A file of the installed HQ build for a request path under /hq/ -> (bytes, content type), or None.

    Only plain names, at most three deep, of the kinds the build is made of; never a hidden file, never
    anything outside the build's folder (links that lead out are refused too).
    """
    rel = path[len("/hq/"):] or "index.html"
    parts = rel.split("/")
    if len(parts) > 3 or not all(_NAME.match(p) for p in parts):
        return None
    ctype = TYPES.get(os.path.splitext(parts[-1])[1].lower())
    if ctype is None:
        return None
    base = os.path.realpath(os.path.expanduser(web_dir))
    full = os.path.realpath(os.path.join(base, *parts))
    if not full.startswith(base + os.sep) or not os.path.isfile(full):
        return None
    data = procfs.read(full, MAX_FILE)
    return None if data is None else (data, ctype)
