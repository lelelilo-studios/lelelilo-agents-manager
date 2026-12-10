"""The full update of the PC (updater/update-pc.sh), as the page shows it.

The Agents Manager only reads here, like everywhere else: the files the update keeps in ~/.local/state/lelelilo-agents-manager/update/
(run.tsv for the run as a whole, steps.tsv with one line per step, run.log with everything it printed) and
whether its one-time setup (install-updater.sh) is in place. Starting an update is the terminal service's job
(terminal/attach.sh --update).
"""

import json
import os
import re
import time

from . import procfs

INSTALLED = "/usr/local/sbin/lelelilo-agents-manager-update-system"      # the root part, as install-updater.sh puts it
RULE = "/etc/sudoers.d/lelelilo-agents-manager-update"                    # its sudo rule (the file itself is root's to read)
REBOOT_FLAG = "/run/reboot-required"
RUN_ID = re.compile(r"^[0-9]{8}-[0-9]{6}$")
STATES = ("pending", "running", "ok", "warn", "fail", "skip", "note")
CHUNK = 64 * 1024               # the most of the log handed out per request
_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[()][A-Za-z0-9]|\x1b[=>78]")
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _int(text, default=0):
    try:
        return int(text)
    except (TypeError, ValueError):
        return default


def _ours(first_line, magic):
    """Is this the first line of one of our files? Those written before the app was renamed (their markers began
    "pch-", for PC Health) are still read: the record of the last update, and of the last ingest, is in them."""
    return first_line in (magic + "\t1", "pch-" + magic[4:] + "\t1") and magic.startswith("lam-")


def parse_run(raw, magic="lam-update-run"):
    """run.tsv -> {key: value}, or None if it is not one. (The wiki's ingest keeps one too, under its own `magic`.)"""
    if not raw:
        return None
    lines = raw.decode("utf-8", "replace").splitlines()
    if not lines or not _ours(lines[0], magic):
        return None
    out = {}
    for line in lines[1:80]:
        key, sep, value = line.partition("\t")
        if sep and key.isidentifier():
            out[key] = value[:400]
    return out if RUN_ID.match(out.get("id", "")) else None


def parse_steps(raw):
    """steps.tsv -> [{"id", "name", "state", "s", "note"}], or None if it is not one."""
    if not raw:
        return None
    lines = raw.decode("utf-8", "replace").splitlines()
    if not lines or not _ours(lines[0], "lam-update-steps"):
        return None
    steps = []
    for line in lines[1:64]:
        f = line.split("\t")
        if len(f) != 5 or f[2] not in STATES:
            continue
        steps.append({"id": f[0][:40], "name": f[1][:60], "state": f[2], "s": _int(f[3]), "note": f[4][:300]})
    return steps


def alive(pid, start):
    """Is process `pid` still the one that started at `start` (field 22 of its stat)?"""
    if pid <= 0:
        return False
    stat = procfs.pid_stat(pid)
    return stat is not None and stat[6] == start


def clean_log(data):
    """Raw bytes of the log -> plain text: no colour codes, and a line that redrew itself (progress) as it ended."""
    text = _ANSI.sub("", data.decode("utf-8", "replace"))
    lines = []
    for line in text.split("\n"):
        line = line.rstrip("\r")
        if "\r" in line:
            line = line.rsplit("\r", 1)[1]
        lines.append(_CTRL.sub("", line))
    return "\n".join(lines)


class Reader:
    """What the page needs to know about the update. The files are read again only when they change."""

    def __init__(self, state_dir, repo_dir):
        self.dir = os.path.join(state_dir, "update")
        self.repo_script = os.path.join(repo_dir, "updater", "update-system.sh")
        self.setup_cmd = "sudo " + os.path.join(repo_dir, "install-updater.sh")
        self._marks = {}
        self._run = None
        self._steps = None
        self._setup = None

    def _changed(self, path):
        try:
            st = os.lstat(path)
            mark = (st.st_mtime_ns, st.st_size, st.st_ino)
        except OSError:
            mark = None
        if self._marks.get(path, 0) == mark:
            return False
        self._marks[path] = mark
        return True

    def _setup_state(self):
        if self._changed(INSTALLED) | self._changed(RULE) | self._changed(self.repo_script) or self._setup is None:
            mine = procfs.read(self.repo_script, 1 << 20)
            theirs = procfs.read(INSTALLED, 1 << 20)
            if not theirs or not os.path.exists(RULE):
                self._setup = "missing"
            else:
                self._setup = "ok" if theirs == mine else "outdated"
        return self._setup

    def summary(self, now=None):
        now = now or time.time()
        run_path, steps_path = self.dir + "/run.tsv", self.dir + "/steps.tsv"
        if self._changed(run_path):
            self._run = parse_run(procfs.read(run_path, 1 << 16))
        if self._changed(steps_path):
            self._steps = parse_steps(procfs.read(steps_path, 1 << 16))
        out = {"state": "never", "setup": self._setup_state(), "setup_cmd": self.setup_cmd,
               "restart": os.path.exists(REBOOT_FLAG), "restart_why": ""}
        run, steps = self._run, self._steps or []
        if run is None:
            return out
        result = run.get("result", "")
        if result == "running":
            state = "running" if alive(_int(run.get("pid")), _int(run.get("pid_start"), -1)) else "interrupted"
        else:
            state = "interrupted" if result == "interrupted" else "done"
        ended = _int(run.get("ended"))
        booted = now - procfs.boot_seconds()
        if run.get("restart") == "1" and ended > booted:          # a restart since then has done it
            out["restart"] = True
            out["restart_why"] = run.get("restart_why", "")
        try:
            log_b = os.lstat(self.dir + "/run.log").st_size
        except OSError:
            log_b = 0
        running = next((k for k, s in enumerate(steps) if s["state"] == "running"), None)
        finished = sum(1 for s in steps if s["state"] not in ("pending", "running"))
        out.update({
            "state": state, "run": run["id"], "started": _int(run.get("started")), "ended": ended,
            "result": result if result in ("ok", "warn", "fail") else None,
            "n": len(steps), "i": (running + 1) if running is not None else min(finished + 1, len(steps)),
            "done_n": finished, "step": steps[running]["name"] if running is not None else "",
            "freed_b": _int(run.get("freed")), "log_b": log_b,
            "attention": [{"name": s["name"], "state": s["state"], "note": s["note"][:200]}
                          for s in steps if s["state"] in ("fail", "warn", "note")][:8],
        })
        if state == "interrupted" and running is not None:
            out["attention"].insert(0, {"name": steps[running]["name"], "state": "fail", "note": "stopped before it finished"})
        return out

    def log_chunk(self, run, after):
        """Part of the log of the current run, as JSON bytes (see log_chunk below)."""
        current = self._run["id"] if self._run else ""
        running = bool(self._run) and self._run.get("result") == "running"
        return log_chunk(self.dir + "/run.log", current, running, run, after)


def log_chunk(path, current, running, run, after):
    """Part of the log at `path` of run `current`, as JSON bytes. `after` is where the page got to (None: the end).
    If the page asks about another run, or past the end, it gets this run from the start (or its end). While the
    run is `running`, a line still being written waits for the next ask."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC)
    except OSError:
        return json.dumps({"run": current, "from": 0, "next": 0, "size": 0, "reset": True, "text": ""}).encode()
    try:
        size = os.fstat(fd).st_size
        reset = run != current or after is None or after > size
        start = after if not reset else (0 if after is not None else max(0, size - CHUNK))
        data = os.pread(fd, min(CHUNK, size - start), start) if size > start else b""
    except OSError:
        data, size, start, reset = b"", 0, 0, True
    finally:
        os.close(fd)
    if reset and after is None and start > 0:                 # from the end: begin at a whole line
        cut = data.find(b"\n")
        start, data = (start + cut + 1, data[cut + 1:]) if cut >= 0 else (start, data)
    if running and len(data) < CHUNK:
        cut = data.rfind(b"\n")                               # a line still being written waits for the next ask
        data = data[:cut + 1] if cut >= 0 else b""
    body = {"run": current, "from": start, "next": start + len(data), "size": size, "reset": reset,
            "text": clean_log(data)}
    return json.dumps(body, separators=(",", ":")).encode()
