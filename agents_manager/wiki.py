"""The wiki of saved links (an Obsidian vault of yours, `wiki_vault` in the settings), for the page at /wiki/.

The Agents Manager only reads here. The vault's notes are read from its `wiki/` folder plus `index.md` and `log.md`; the
raw snapshots in `raw/` are never shown (Obsidian hides them too), and nothing outside the vault is reached: links
are not followed, hidden files are skipped, and a visitor names a note only by its id, which is looked up in the
list made here. Adding links and running the ingest are the terminal service's job (terminal/attach.sh
--wiki-add, wiki/ingest.sh); what that run is doing is read from its own files in ~/.local/state/lelelilo-agents-manager/wiki/.
"""

import json
import os
import re
import stat
import threading
import time
import zlib

from . import procfs, updates

MAX_NOTES = 5000
MAX_NOTE = 1 << 20              # bytes read of one note
MAX_DEPTH = 3                   # wiki/sources/x/<note>.md
RESCAN_S = 5.0
PLACEHOLDER = "_To be written._"     # a note the ingest has made but not yet written (tools/wiki.py)
INBOX_MAX = 40                  # files listed from the inbox
RUN_MAGIC = "lam-wiki-run"

# The note's kind, by the folder it is in.
KINDS = {"sources": "post", "tools": "tool", "topics": "topic", "people": "person", "reports": "report",
         "answers": "answer"}
# What the page's lists and filters use, by kind. Everything else in a note's properties stays in the note.
FIELDS = {
    "post": ("platform", "author", "posted", "saved", "saved_times", "likes", "views", "bookmarks", "comments",
             "reposts", "replies", "duration_min", "needs_transcript", "status", "url", "tools"),
    "tool": ("kind", "repo", "stars", "forks", "language", "license", "created", "last_push", "archived",
             "saved_times", "status", "url", "homepage"),
    "topic": ("sources", "tools_count"),
    "person": ("platform", "handle", "followers", "saved_posts", "url"),
}
_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,40}$")
_NUM = re.compile(r"^-?[0-9]{1,15}(\.[0-9]{1,6})?$")
_ITEM = re.compile(r'\s*("(?:[^"\\]|\\.)*"|\'(?:[^\']|\'\')*\'|[^,]+)\s*(?:,|$)')
_WIKILINK = re.compile(r"\[\[([^\[\]|#\n]{1,200})(?:#[^\[\]|\n]*)?(?:\|[^\[\]\n]*)?\]\]")
_ONLY_LINK = re.compile(r"^\[\[([^\[\]|#]{1,200})(?:#[^\[\]|]*)?(?:\|[^\[\]]*)?\]\]$")
_URL = re.compile(r"https?://[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]+")
_MARKUP = re.compile(r"\[\[([^\]|]*\|)?|\]\]|\*\*|__|`|^#+ |^> ?|%%[^%]*%%", re.M)
_SPACES = re.compile(r"\s+")


def unquote(text):
    """A query value as the page sent it (%XX escapes, "+" for a space) -> text. Bytes that are not UTF-8 become
    U+FFFD. Done here because the standard decoder brings in more modules than the server should load."""
    out = bytearray()
    raw = text.encode("ascii", "replace")
    i = 0
    while i < len(raw):
        c = raw[i]
        if c == 0x25 and _hex2(raw[i + 1:i + 3]) is not None:
            out.append(_hex2(raw[i + 1:i + 3]))
            i += 3
            continue
        out.append(0x20 if c == 0x2B else c)
        i += 1
    return out.decode("utf-8", "replace")


def _hex2(pair):
    if len(pair) != 2:
        return None
    try:
        return int(pair.decode("ascii"), 16)
    except ValueError:
        return None


def query_value(query, key):
    for pair in query.split("&"):
        k, _, v = pair.partition("=")
        if k == key:
            return v
    return ""


def _scalar(text):
    """One YAML value as tools/wiki.py writes them: "quoted", 'quoted', a number, true/false, or plain text."""
    text = text.strip()
    if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        try:
            return json.loads(text)
        except ValueError:
            return text[1:-1]
    if len(text) >= 2 and text[0] == "'" and text[-1] == "'":
        return text[1:-1].replace("''", "'")
    if text in ("true", "false"):
        return text == "true"
    if text in ("", "null", "~"):
        return None
    if _NUM.match(text):
        return float(text) if "." in text else int(text)
    return text


def frontmatter(text):
    """The properties block at the top of a note -> (dict, where the body starts). Only the plain YAML the
    vault uses: key: value, inline [a, b] lists and block "- item" lists."""
    if not text.startswith("---\n"):
        return {}, 0
    end = text.find("\n---\n", 3)
    if end < 0:
        if not text.endswith("\n---"):
            return {}, 0
        end = len(text) - 4
    props, key = {}, None
    for line in text[4:end].split("\n")[:300]:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        stripped = line.lstrip()
        if stripped.startswith("- ") or stripped == "-":
            if key is not None:
                value = props.get(key)
                if not isinstance(value, list):
                    value = props[key] = []
                if len(value) < 200:
                    value.append(_scalar(stripped[2:]))
            continue
        name, sep, value = line.partition(":")
        if not sep or line[:1] in (" ", "\t") or not _KEY.match(name):
            key = None
            continue
        key, value = name, value.strip()
        if value.startswith("[") and value.endswith("]"):
            props[key] = [_scalar(m.group(1)) for m in _ITEM.finditer(value[1:-1]) if m.group(1).strip()][:200]
        else:
            props[key] = _scalar(value)
    return props, min(len(text), end + 5)


def link_name(value):
    """"[[name]]" or "[[name|label]]" -> name; anything else as it is (or None if it is not text)."""
    if not isinstance(value, str):
        return None
    m = _ONLY_LINK.match(value.strip())
    return m.group(1).strip() if m else value.strip()


def _names(value):
    if isinstance(value, list):
        return [n for n in (link_name(v) for v in value) if n][:40]
    n = link_name(value)
    return [n] if n else []


def _kind(rel, props):
    parts = rel.split("/")
    if parts[0] == "wiki" and len(parts) > 2:
        return KINDS.get(parts[1], "page")
    return "page"


def _platform(rel):
    parts = rel.split("/")
    return parts[2] if len(parts) == 4 and parts[1] == "sources" else None


def _plain(text):
    return _SPACES.sub(" ", _MARKUP.sub("", text)).strip()


class Note:
    __slots__ = ("rel", "name", "kind", "mark", "text", "body_at", "props", "links", "low", "unwritten")

    def __init__(self, rel, mark, data):
        self.rel = rel
        self.name = rel.rsplit("/", 1)[-1][:-3]
        self.mark = mark
        self.text = data.decode("utf-8", "replace")
        self.props, self.body_at = frontmatter(self.text)
        self.kind = _kind(rel, self.props)
        body = self.text[self.body_at:]
        links = {m.group(1).strip() for m in _WIKILINK.finditer(body)}
        for key in ("topics", "tools", "author"):
            links.update(_names(self.props.get(key)))
        links.discard(self.name)
        self.links = links
        self.low = (self.name + "\n" + str(self.props.get("title") or "") + "\n" + body).lower()
        self.unwritten = PLACEHOLDER in body

    def row(self, nid):
        """The note in the list the page filters and sorts."""
        p = self.props
        row = {"id": nid, "name": self.name, "type": self.kind}
        title = p.get("title")
        if isinstance(title, str) and title:
            row["title"] = title[:200]
        summary = p.get("summary")
        if isinstance(summary, str) and summary:
            row["summary"] = summary[:400]
        topics = _names(p.get("topics"))
        if topics:
            row["topics"] = topics
        if p.get("safety") in ("ok", "review", "blocked"):
            row["safety"] = p["safety"]
        if self.unwritten:
            row["unwritten"] = True
        platform = _platform(self.rel)
        if platform:
            row["platform"] = platform
        for key in FIELDS.get(self.kind, ()):
            value = p.get(key)
            if key in ("author", "tools"):
                value = _names(value) if key == "tools" else link_name(value)
            if value in (None, "", []):
                continue
            if isinstance(value, str):
                value = value[:300]
            row[key] = value
        if self.kind == "person" and isinstance(p.get("name"), str):
            row["full_name"] = p["name"][:120]
        return row


class State:
    """One reading of the vault. Never changed once made: a new reading replaces it whole."""

    def __init__(self, notes, stamp, vault=""):
        self.stamp = stamp
        self.notes = {}             # id -> Note
        self.ids = {}               # note name -> id
        for note in sorted(notes, key=lambda n: n.rel):
            if note.name in self.ids:
                continue                                    # a second note of the same name: links reach the first
            nid = "%08x" % zlib.crc32(note.name.encode())
            while nid in self.notes:
                nid = "%08x" % zlib.crc32(nid.encode())
            self.notes[nid] = note
            self.ids[note.name] = nid
        self.back = {}              # id -> [ids of the notes that link to it]
        for nid, note in self.notes.items():
            for target in note.links:
                tid = self.ids.get(target)
                if tid is not None:
                    self.back.setdefault(tid, []).append(nid)
        self.unwritten = sum(1 for n in self.notes.values() if n.unwritten)
        rows = [note.row(nid) for nid, note in self.notes.items()]
        self.index = json.dumps({"v": 1, "stamp": stamp, "vault": vault, "notes": rows}, separators=(",", ":"),
                                ensure_ascii=False).encode()
        self.etag = b'"w%s-%08x"' % (stamp.encode(), zlib.crc32(self.index))
        self.index_gz = None        # made on first ask


class Vault:
    """The vault, read again when it changes (looked at no more than every few seconds)."""

    def __init__(self, root, state_dir):
        self.root = os.path.realpath(os.path.expanduser(root)) if root else ""
        self.run_dir = os.path.join(state_dir, "wiki")
        self.lock = threading.Lock()
        self.state = None
        self.checked = 0.0
        self.cache = {}             # rel -> Note

    def present(self):
        return bool(self.root) and os.path.isdir(os.path.join(self.root, "wiki"))

    def _walk(self):
        """(rel, full path) of every note the page may show."""
        found = []
        for top in ("index.md", "log.md"):
            found.append((top, os.path.join(self.root, top)))
        stack = [("wiki", os.path.join(self.root, "wiki"), 1)]
        while stack and len(found) < MAX_NOTES:
            rel, path, depth = stack.pop()
            try:
                entries = list(os.scandir(path))
            except OSError:
                continue
            for e in entries:
                if e.name.startswith(".") or any(ord(c) < 32 for c in e.name):
                    continue
                try:
                    if e.is_symlink():
                        continue                            # never followed: nothing outside the vault is read
                    if e.is_dir(follow_symlinks=False):
                        if depth < MAX_DEPTH:
                            stack.append((rel + "/" + e.name, e.path, depth + 1))
                    elif e.name.endswith(".md") and len(e.name) > 3 and e.is_file(follow_symlinks=False):
                        found.append((rel + "/" + e.name, e.path))
                except OSError:
                    continue
        return found[:MAX_NOTES]

    def get(self):
        """The current reading of the vault, or None if there is none."""
        if not self.present():
            return None
        now = time.monotonic()
        if self.state is not None and now - self.checked < RESCAN_S:
            return self.state
        with self.lock:
            if self.state is not None and time.monotonic() - self.checked < RESCAN_S:
                return self.state
            notes, marks = [], []
            seen = {}
            for rel, full in self._walk():
                try:
                    st = os.lstat(full)
                except OSError:
                    continue
                if not stat.S_ISREG(st.st_mode):
                    # Plain files only. index.md and log.md are named outright, not found by the walk below
                    # the wiki folder (which skips links), so a link there would show a file from anywhere.
                    continue
                mark = (st.st_mtime_ns, st.st_size, st.st_ino)
                note = self.cache.get(rel)
                if note is None or note.mark != mark:
                    data = procfs.read(full, MAX_NOTE, nofollow=True)
                    if data is None:
                        continue
                    note = Note(rel, mark, data)
                seen[rel] = note
                notes.append(note)
                marks.append("%s\0%d\0%d" % (rel, mark[0], mark[1]))
            self.cache = seen
            stamp = "%08x" % zlib.crc32("\n".join(sorted(marks)).encode())
            if self.state is None or self.state.stamp != stamp:
                self.state = State(notes, stamp, os.path.basename(self.root))
            self.checked = time.monotonic()
            return self.state

    # ------------------------------------------------------------------ answers for the page (JSON bytes)

    def note_bytes(self, nid):
        st = self.get()
        note = st.notes.get(nid) if st and len(nid) == 8 else None
        if note is None:
            return None
        own = {st.ids[n] for n in note.links if n in st.ids}
        back = [b for b in st.back.get(nid, []) if b not in own][:300]      # those its own text does not list already
        folder = note.rel.rsplit("/", 1)[0] if "/" in note.rel else ""
        return json.dumps({"id": nid, "name": note.name, "folder": folder, "text": note.text, "back": back},
                          separators=(",", ":"), ensure_ascii=False).encode()

    def search_bytes(self, query):
        """Notes whose name or text has every word of `query`: the best 50, each with a few words around the
        first match."""
        words = [w for w in query.lower().split() if w][:6]
        st = self.get()
        hits = []
        if st and words:
            for nid, note in st.notes.items():
                low = note.low
                if not all(w in low for w in words):
                    continue
                head = low[:low.find("\n", len(note.name) + 1) + 1]
                score = sum(3 if w in head else 0 for w in words) + sum(min(low.count(w), 20) for w in words)
                hits.append((-score, note.name, nid, note))
            hits.sort()
        out = []
        for _score, _name, nid, note in hits[:50]:
            body = note.text[note.body_at:]
            at = body.lower().find(words[0])
            if at < 0:
                at = 0
            start = max(0, at - 70)
            snippet = _plain(body[start:at + 150])
            out.append({"id": nid, "snippet": ("…" if start else "") + snippet[:220]})
        return json.dumps({"q": query, "total": len(hits), "hits": out}, separators=(",", ":"),
                          ensure_ascii=False).encode()

    def inbox(self):
        """Files waiting in raw/inbox/ for the next ingest, with the links in each (first few)."""
        out = []
        path = os.path.join(self.root, "raw", "inbox")
        try:
            entries = sorted(os.scandir(path), key=lambda e: e.name)
        except OSError:
            return out
        for e in entries:
            if e.name.startswith(".") or not e.name.lower().endswith((".md", ".txt")):
                continue
            try:
                if not e.is_file(follow_symlinks=False):
                    continue
                mtime = int(e.stat(follow_symlinks=False).st_mtime)
            except OSError:
                continue
            data = procfs.read(e.path, 1 << 20) or b""
            links = _URL.findall(data.decode("utf-8", "replace"))
            out.append({"file": e.name[:120], "at": mtime, "count": len(links), "links": [u[:300] for u in links[:20]]})
            if len(out) >= INBOX_MAX:
                break
        return out

    def run(self):
        """The last ingest started from the page, from wiki/ingest.sh's own files."""
        info = updates.parse_run(procfs.read(os.path.join(self.run_dir, "run.tsv"), 1 << 16), RUN_MAGIC)
        if info is None:
            return None, {"state": "never"}
        result = info.get("result", "")
        if result in ("running", "waiting"):
            live = updates.alive(updates._int(info.get("pid")), updates._int(info.get("pid_start"), -1))
            state = result if live else "interrupted"
        else:
            state = result if result in ("ok", "fail", "interrupted") else "done"
        try:
            log_b = os.lstat(os.path.join(self.run_dir, "run.log")).st_size
        except OSError:
            log_b = 0
        report = procfs.read(os.path.join(self.run_dir, "report.txt"), 16 << 10)
        return info, {
            "state": state, "run": info["id"], "started": updates._int(info.get("started")),
            "ended": updates._int(info.get("ended")), "pass": updates._int(info.get("pass")),
            "links": updates._int(info.get("links")), "note": info.get("note", "")[:300], "log_b": log_b,
            "report": updates.clean_log(report)[:16000] if report else "",
        }

    def status_bytes(self):
        st = self.get()
        _info, run = self.run()
        body = {"vault": st is not None, "notes": len(st.notes) if st else 0,
                "unwritten": st.unwritten if st else 0, "inbox": self.inbox(), "run": run}
        return json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode()

    def log_bytes(self, run, after):
        info, _ = self.run()
        running = bool(info) and info.get("result") in ("running", "waiting")
        return updates.log_chunk(os.path.join(self.run_dir, "run.log"), info["id"] if info else "", running, run, after)
