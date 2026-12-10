"""Claude Code sessions in the cloud, started from this PC with the cloud-subagents skill.

The skill keeps a log of every launch and every message it sends, one tab-separated line each, in
~/.claude/cloud-subagents/index.tsv:

    time kind project mode repo_dir branch folder env session title launch_commit source [parent github model effort]

`parent` is the local Claude Code session that launched the cloud session or sent it the message, `github` the
owner/repo its branch lives in (older lines lack the last four columns). A cloud session works on that branch: it
pushes a commit after each step and writes <folder>/RESULT.md last. Nothing on this PC knows a cloud session's
state, so it is read from the branch: one GitHub GraphQL query, through the `gh` program and the user's own login
(this module never sees a token), asks for every session that has not finished for the branch's last commit, the
last commit that wrote RESULT.md, and how many commits it has since the launch. It is a `query`, never a
`mutation`, so nothing is changed on GitHub, and nothing is fetched into the user's repos. What a session wrote is
never read: only commit times, the first line of the last commit's message, and whether RESULT.md was written.
"""

import calendar
import json
import os
import re
import subprocess
import threading
import time

from . import procfs
from .agents_claude import clean

HOME = os.path.expanduser("~")
INDEX = HOME + "/.claude/cloud-subagents/index.tsv"
GH = "/usr/bin/gh"
READ_S = 8 * 86400          # log lines older than this are not looked at
DONE_S = 7 * 86400          # a finished session stays listed (under the page's fold) this long
SHOW_S = 24 * 3600          # one that has not finished but shows no sign of life is listed this long
CHECK_S = (60, 300)         # seconds between looks at GitHub: someone watching the page, nobody watching
START_S = 15 * 60           # no commit this long after the launch: it may not have started
QUIET_S = 20 * 60           # no commit this long while working: it may be stuck, or asking something
STALE_S = 10 * 60           # failed looks for this long: say that its state is unknown
BATCH = 20                  # sessions per query
TIMEOUT_S = 20
RETRY_S = 5                 # a look that failed outright is tried once more after this, before it counts as failed

_SESSION = re.compile(r"^session_[A-Za-z0-9]{8,64}$")
_BRANCH = re.compile(r"^[A-Za-z0-9._/-]{1,200}$")
_SLUG = re.compile(r"^[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}$")
_PARENT = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
_MODEL = re.compile(r"^[A-Za-z0-9._:\[\]-]{1,64}$")
_OID = re.compile(r"^[0-9a-f]{40}$")
_EFFORTS = ("low", "medium", "high", "xhigh", "max")
_GH_URL = re.compile(r"^\s*url\s*=\s*(?:https://|ssh://)?(?:git@)?github\.com[:/]([^/\s]+/[^/\s]+?)(?:\.git)?/?\s*$")


def _epoch(text):
    """'2026-11-29T15:41:08Z' -> seconds since 1970, or None."""
    try:
        return calendar.timegm(time.strptime(str(text), "%Y-%m-%dT%H:%M:%SZ"))
    except (TypeError, ValueError):
        return None


def origin_slug(repo):
    """owner/repo of the GitHub `origin` of the git repo in this folder, read from its config file, or ""."""
    raw = procfs.read1(os.path.join(repo, ".git", "config"), 65536)
    if not raw:
        return ""
    inside = False
    for line in raw.decode("utf-8", "replace").splitlines():
        s = line.strip()
        if s.startswith("["):
            inside = s.replace(" ", "") in ('[remote"origin"]',)
            continue
        m = _GH_URL.match(line) if inside else None
        if m and _SLUG.match(m.group(1)):
            return m.group(1)
    return ""


def read_index(raw, now, slug_of=origin_slug):
    """The log's lines -> {branch: session}, for sessions launched or messaged in the last READ_S seconds.

    A session: {"time", "branch", "folder", "env", "session", "title", "launch", "github", "model", "effort",
    "parent", "asked"}. `asked` lists when each message was sent, oldest first; `parent` is the local session that
    launched it or, once it has been messaged, the one that sent the last message (when known).
    """
    out = {}
    slugs = {}
    for line in raw.decode("utf-8", "replace").splitlines():
        f = line.split("\t")
        if len(f) < 12 or f[1] not in ("launch", "message"):
            continue
        at = _epoch(f[0])
        branch, folder, session = f[5], f[6], f[8]
        if at is None or not _BRANCH.match(branch) or not _BRANCH.match(folder) or not _SESSION.match(session):
            continue
        parent = f[12] if len(f) > 12 and _PARENT.match(f[12]) else ""
        if f[1] == "launch":
            github = f[13] if len(f) > 13 and _SLUG.match(f[13]) else ""
            if not github:
                repo = f[4]
                if repo not in slugs:
                    slugs[repo] = slug_of(repo) if repo.startswith("/") else ""
                github = slugs[repo]
            out[branch] = {
                "time": at, "branch": branch, "folder": folder, "env": clean(f[7], 40), "session": session,
                "title": clean(f[9], 80), "launch": f[10] if _OID.match(f[10]) else "", "github": github,
                "model": f[14] if len(f) > 14 and _MODEL.match(f[14]) else "",
                "effort": f[15] if len(f) > 15 and f[15] in _EFFORTS else "",
                "parent": parent, "asked": [],
            }
        elif branch in out:
            s = out[branch]
            s["asked"].append(at)
            if parent:
                s["parent"] = parent
    return {b: s for b, s in out.items() if max([s["time"]] + s["asked"]) >= now - READ_S}


def build_query(sessions):
    """-> (query text, its variables) asking about these sessions' branches, one alias per session."""
    heads, parts, values = [], [], {}
    for i, s in enumerate(sessions):
        owner, name = s["github"].split("/", 1)
        heads.append("$o%d: String!, $n%d: String!, $r%d: String!, $p%d: String!, $s%d: GitTimestamp!" % ((i,) * 5))
        parts.append(
            "a%d: repository(owner: $o%d, name: $n%d) { ref(qualifiedName: $r%d) { target { ... on Commit {"
            " oid committedDate messageHeadline"
            " result: history(first: 1, path: $p%d) { nodes { committedDate } }"
            " made: history(since: $s%d) { totalCount } } } } }" % ((i,) * 6))
        values.update({"o%d" % i: owner, "n%d" % i: name, "r%d" % i: "refs/heads/" + s["branch"],
                       "p%d" % i: s["folder"] + "/RESULT.md",
                       "s%d" % i: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(s["time"]))})
    return "query(%s) { %s }" % (", ".join(heads), " ".join(parts)), values


def gh_args(query, values):
    """The one command this module runs: a GraphQL query through `gh`, every value passed as a plain string."""
    args = [GH, "api", "graphql", "-f", "query=" + query]
    for k in sorted(values):
        args += ["-f", "%s=%s" % (k, values[k])]
    return args


def parse_reply(raw, n):
    """gh's answer -> one entry per session asked about: a dict of what the branch shows, or None if GitHub
    gave nothing for it (a repo it cannot see). A dict: {"gone"} when the branch is not there, else
    {"head", "head_at", "subject", "result_at", "made"}."""
    try:
        d = json.loads(raw or b"")
    except ValueError:
        return None
    data = d.get("data") if isinstance(d, dict) else None
    if not isinstance(data, dict):
        return None
    out = []
    for i in range(n):
        repo = data.get("a%d" % i)
        if not isinstance(repo, dict):
            out.append(None)
            continue
        ref = repo.get("ref")
        target = ref.get("target") if isinstance(ref, dict) else None
        if not isinstance(target, dict):
            out.append({"gone": True})
            continue
        nodes = (target.get("result") or {}).get("nodes") or []
        made = (target.get("made") or {}).get("totalCount")
        oid = target.get("oid")
        out.append({"gone": False, "head": oid if isinstance(oid, str) and _OID.match(oid) else "",
                    "head_at": _epoch(target.get("committedDate")),
                    "subject": clean(target.get("messageHeadline") or "", 100),
                    "result_at": _epoch(nodes[0].get("committedDate")) if nodes and isinstance(nodes[0], dict) else None,
                    "made": made if isinstance(made, int) and made >= 0 else None})
    return out


def has_commits(s, seen):
    """Has the session pushed anything since its launch? Counted when GitHub said how many commits the branch has
    since the launch time (the launch commit is one of them), otherwise told from the last commit."""
    if not seen or seen.get("gone"):
        return False
    made = seen.get("made")
    if made is not None:
        return made > 1
    return bool(seen.get("head")) and seen["head"] != s["launch"]


def judge(s, seen, error, now):
    """What a session is doing -> (state, words, note, since). state is starting | working | quiet | finished |
    gone | unknown; `since` is when that began (or None)."""
    asked = s["asked"][-1] if s["asked"] else None
    since = max(s["time"], asked or 0)
    if seen is None or (error and now - seen["checked"] >= STALE_S):
        if error:
            return "unknown", "Can't check", error, None
        return "starting", "Starting", "not looked at on GitHub yet", s["time"]
    if seen.get("gone"):
        return "gone", "Branch gone", "its branch is no longer on GitHub", None
    result_at = seen.get("result_at")
    if result_at and result_at >= since:
        return "finished", "Finished", "result ready", result_at
    started = has_commits(s, seen)
    last = seen.get("head_at") or 0
    if not started and not asked:
        if now - s["time"] >= START_S:
            return "quiet", "Quiet", "no commit yet: still setting up, or it did not start", s["time"]
        return "starting", "Starting", "no commit yet", s["time"]
    active = max(since, last if started else 0)
    if now - active >= QUIET_S:
        return "quiet", "Quiet", "may be stuck, or asking something", active
    return "working", "Working", "on your follow-up" if asked else "", None


def _valid_seen(g):
    """A saved look at a branch, checked field by field before it is believed (it comes from a file)."""
    if not isinstance(g, dict) or not isinstance(g.get("checked"), (int, float)):
        return None
    if g.get("gone") is True:
        return {"gone": True, "checked": g["checked"]}
    num = lambda v: v is None or (isinstance(v, int) and v >= 0)
    if not (isinstance(g.get("head"), str) and (g["head"] == "" or _OID.match(g["head"])) and num(g.get("head_at"))
            and num(g.get("result_at")) and num(g.get("made")) and isinstance(g.get("subject"), str)):
        return None
    return {"gone": False, "head": g["head"], "head_at": g["head_at"], "subject": clean(g["subject"], 100),
            "result_at": g["result_at"], "made": g["made"], "checked": g["checked"]}


class Watcher:
    """Reads the skill's log, asks GitHub about the sessions that have not finished, and keeps what it learnt.

    `step` runs on a thread of its own (a look at GitHub can take seconds); `export` is called by the sampler and
    only reads what the last step left behind.
    """

    def __init__(self, index=INDEX, run=None, sleep=None):
        self.index = index
        self.run = run or self._gh
        self.sleep = sleep or time.sleep       # the monitor passes a wait that ends early when it stops
        self.sessions = {}           # branch -> session (read_index)
        self.seen = {}               # branch -> what the branch showed when last looked at, plus "checked"
        self.due = {}                # branch -> time of the next look
        self.failed = {}             # branch -> why the last look at it failed (absent when it worked)
        self.error = ""              # why the last look failed, or ""
        self.status = "no log"       # for the monitor's sources
        self.dirty = False           # a session has finished since the last save
        self._mark = None
        self._lock = threading.Lock()

    @staticmethod
    def _gh(args):
        """-> (stdout bytes, error text or "")."""
        env = dict(os.environ, GH_PROMPT_DISABLED="1", GH_NO_UPDATE_NOTIFIER="1", NO_COLOR="1", GH_SPINNER_DISABLED="1")
        try:
            r = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               timeout=TIMEOUT_S, check=False, env=env)
        except FileNotFoundError:
            return b"", "the gh program is not installed"
        except subprocess.TimeoutExpired:
            return b"", "GitHub did not answer in %d s" % TIMEOUT_S
        except (OSError, subprocess.SubprocessError) as e:
            return b"", "gh could not run (%s)" % type(e).__name__
        if r.returncode != 0:
            said = r.stderr.decode("utf-8", "replace").strip().splitlines()
            return r.stdout, clean(said[0] if said else "gh failed (exit %d)" % r.returncode, 100)
        return r.stdout, ""

    def _read(self, now):
        try:
            st = os.stat(self.index)
        except OSError:
            self.sessions, self.status = {}, "no log"
            return
        mark = (st.st_size, st.st_mtime_ns)
        if mark == self._mark:
            return
        raw = procfs.read_tail(self.index, 1 << 20)
        if raw is None:
            return
        self._mark = mark
        fresh = read_index(raw[0] if raw[1] <= 1 << 20 else raw[0].split(b"\n", 1)[-1], now)
        for b, s in fresh.items():
            old = self.sessions.get(b)
            if old is None or old["asked"] != s["asked"] or old["time"] != s["time"]:
                self.due[b] = 0              # new, or messaged again: look now
        with self._lock:
            self.sessions = fresh
            for b in list(self.seen) + list(self.failed):
                if b not in fresh:
                    self.seen.pop(b, None)
                    self.due.pop(b, None)
                    self.failed.pop(b, None)

    def step(self, now, watched):
        """Read the log if it changed, then ask GitHub about the sessions that are due. Returns how many."""
        self._read(now)
        ask, later = [], False
        for b, s in self.sessions.items():
            g = self.seen.get(b)
            state = judge(s, g, "", now)[0]
            if state in ("finished", "gone") or not s["github"]:
                continue
            if g is not None and max([s["time"]] + s["asked"] + [g.get("head_at") or 0]) < now - SHOW_S:
                continue                      # no news for a day: no longer listed, no longer asked about
            if now < self.due.get(b, 0):
                later = True                  # looked at again soon: what the last look said still stands
                continue
            ask.append(s)                     # (one never looked at is asked about once, to learn if it finished)
        if not ask:
            if not later and self.error:
                # Nobody is left to ask about (finished, gone quiet, or taken off the log), so there will be no
                # next look to clear a failure of the last one: it would stay shown for good.
                self.error = ""
                self.status = "ok"
            if self.sessions and not self.error:
                self.status = "ok"
            return 0
        error = ""
        for i in range(0, len(ask), BATCH):
            part = ask[i:i + BATCH]
            args = gh_args(*build_query(part))
            out, why = self.run(args)
            got = parse_reply(out, len(part))
            if got is None:
                # No answer at all: on this PC that is mostly a name lookup that stalled (the internet provider's
                # DNS servers do, for seconds at a time), so one more try a little later, before saying so.
                self.sleep(RETRY_S)
                out, why = self.run(args)
                got = parse_reply(out, len(part))
            if got is None:
                error = why or "GitHub's answer could not be read"
                for s in part:
                    self.failed[s["branch"]] = error
                continue
            with self._lock:
                for s, g in zip(part, got):
                    if g is not None:
                        g["checked"] = now
                        self.seen[s["branch"]] = g
                        self.failed.pop(s["branch"], None)
                        if judge(s, g, "", now)[0] in ("finished", "gone"):
                            self.dirty = True
                    else:
                        self.failed[s["branch"]] = why or "GitHub said nothing about it"
            if why and any(g is None for g in got):
                error = why
        wait = CHECK_S[0] if watched else CHECK_S[1]
        for s in ask:
            self.due[s["branch"]] = now + wait
        self.error = error
        self.status = "error: " + error if error else "ok"
        return len(ask)

    def dump(self, now):
        """What was seen of the sessions that are done (finished, or their branch gone), as bytes to keep: after a
        restart they are known to be done without asking GitHub, which may not answer just then."""
        with self._lock:
            done = {b: g for b, g in self.seen.items()
                    if b in self.sessions and judge(self.sessions[b], g, "", now)[0] in ("finished", "gone")}
        return json.dumps({"v": 1, "done": done}, separators=(",", ":")).encode()

    def load(self, raw):
        """Take back what `dump` kept. A message sent since then still makes a session be looked at again."""
        try:
            d = json.loads(raw or b"")
        except ValueError:
            return
        done = d.get("done") if isinstance(d, dict) and d.get("v") == 1 else None
        if not isinstance(done, dict):
            return
        with self._lock:
            for b, g in list(done.items())[:500]:
                g = _valid_seen(g)
                if g is not None and isinstance(b, str) and _BRANCH.match(b):
                    self.seen[b] = g

    def export(self, now):
        """The sessions to show, newest first: a list of plain dicts for the snapshot."""
        with self._lock:
            seen = dict(self.seen)
            failed = dict(self.failed)
            sessions = list(self.sessions.values())
        rows = []
        for s in sessions:
            g = seen.get(s["branch"])
            trouble = failed.get(s["branch"], "") if s["github"] else "its GitHub repo is not known"
            state, word, note, since = judge(s, g, trouble, now)
            last = max([s["time"]] + s["asked"] + [(g or {}).get("head_at") or 0])
            if state == "finished" and now - since > DONE_S or state != "finished" and now - last > SHOW_S:
                continue
            started = has_commits(s, g)
            made = g.get("made") if g else None
            task = s["title"].split("/", 1)[-1]
            rows.append({
                "id": s["session"], "title": s["title"], "task": task, "env": s["env"], "model": s["model"],
                "effort": s["effort"], "state": state, "word": word, "note": note, "since": since,
                "launched": s["time"], "followups": len(s["asked"]), "branch": s["branch"],
                "url": "https://claude.ai/code/" + s["session"],
                "branch_url": "https://github.com/%s/tree/%s" % (s["github"], s["branch"]) if s["github"] else "",
                "last_commit": {"at": g["head_at"], "subject": g["subject"]} if started else None,
                "commits": max(0, made - 1) if isinstance(made, int) else None,
                "checked": g["checked"] if g else None,
                # the last look at GitHub failed (the state shown is the one seen before), and why
                "trouble": trouble if state not in ("finished", "gone", "unknown") else "",
                "worked": last,             # its last sign of life: launch, message or commit
                "parent": s["parent"],
            })
        rows.sort(key=lambda r: -r["launched"])
        return rows
