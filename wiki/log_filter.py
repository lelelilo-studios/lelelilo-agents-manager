"""Claude Code's stream of events (claude -p --output-format stream-json) -> a log a person can read.

    claude -p ... --output-format stream-json --verbose | python3 -I log_filter.py REPORT OUTCOME

Prints one line per thing done (the commands run, the files written, what Claude says) to the log, and leaves no
tool output in it. At the end it writes Claude's closing report to REPORT and "ok" (or "error <kind>") to OUTCOME,
for wiki/ingest.sh and the page. Used by wiki/ingest.sh only.
"""

import json
import os
import sys

WIDTH = 220


def short(text, width=WIDTH):
    text = " ".join(str(text).split())
    return text if len(text) <= width else text[:width - 1] + "…"


def where(path, cwd):
    path = str(path or "")
    if cwd and path.startswith(cwd + "/"):
        return path[len(cwd) + 1:]
    home = os.path.expanduser("~")
    return "~" + path[len(home):] if path.startswith(home + "/") else path


def tool_line(block, cwd):
    name = block.get("name") or "?"
    args = block.get("input") if isinstance(block.get("input"), dict) else {}
    if name == "Bash":
        return "$ " + short(args.get("command", ""))
    if name in ("Read", "Write", "Edit", "MultiEdit", "NotebookEdit"):
        return name + " " + short(where(args.get("file_path") or args.get("notebook_path"), cwd))
    if name in ("Agent", "Task"):
        return "Sub-agent: " + short(args.get("description") or args.get("prompt", ""), 120)
    if name in ("Glob", "Grep"):
        return name + " " + short(args.get("pattern", ""), 120)
    if name == "TodoWrite":
        todos = args.get("todos") if isinstance(args.get("todos"), list) else []
        doing = [t.get("content") for t in todos if isinstance(t, dict) and t.get("status") == "in_progress"]
        return "Plan: " + short(doing[0], 160) if doing else ""
    return name


def result_text(content):
    if isinstance(content, list):
        content = " ".join(c.get("text", "") for c in content if isinstance(c, dict))
    return str(content or "")


def main(report_path, outcome_path):
    cwd = ""
    outcome = "error no result"
    for raw in sys.stdin:
        raw = raw.strip()
        if not raw:
            continue
        try:
            ev = json.loads(raw)
        except ValueError:
            print(short(raw))                     # not an event: something Claude Code printed itself
            continue
        if not isinstance(ev, dict):
            continue
        kind = ev.get("type")
        inner = "  ↳ " if ev.get("parent_tool_use_id") else ""
        if kind == "system" and ev.get("subtype") == "init":
            cwd = ev.get("cwd") or ""
            print("Claude Code started" + (" (" + str(ev["model"]) + ")" if ev.get("model") else "") + ".")
        elif kind == "assistant":
            msg = ev.get("message") if isinstance(ev.get("message"), dict) else {}
            for block in msg.get("content") or []:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "text" and block.get("text", "").strip() and not inner:
                    print()
                    print(block["text"].strip()[:3000])
                elif block.get("type") == "tool_use":
                    line = tool_line(block, cwd)
                    if line:
                        print(inner + "▸ " + line)
        elif kind == "user":
            msg = ev.get("message") if isinstance(ev.get("message"), dict) else {}
            for block in msg.get("content") or []:
                if isinstance(block, dict) and block.get("type") == "tool_result" and block.get("is_error"):
                    print(inner + "  ✗ " + short(result_text(block.get("content")).strip().split("\n")[0], 200))
        elif kind == "result":
            ok = not ev.get("is_error") and ev.get("subtype") == "success"
            outcome = "ok" if ok else "error " + str(ev.get("subtype") or "unknown")
            report = str(ev.get("result") or "").strip()
            with open(report_path, "w") as f:
                f.write(report + "\n")
            mins = (ev.get("duration_ms") or 0) / 60000
            print()
            print("Claude finished: %s, %d turns, %.1f min." % ("ok" if ok else outcome, ev.get("num_turns") or 0, mins))
            for d in (ev.get("permission_denials") or [])[:20]:
                if isinstance(d, dict):
                    args = d.get("tool_input") if isinstance(d.get("tool_input"), dict) else {}
                    print("  not allowed: " + short(str(d.get("tool_name")) + " " + str(args.get("command") or args.get("file_path") or ""), 200))
        sys.stdout.flush()
    with open(outcome_path, "w") as f:
        f.write(outcome + "\n")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: log_filter.py REPORT OUTCOME")
    main(sys.argv[1], sys.argv[2])
