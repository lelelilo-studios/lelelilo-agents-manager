"""Command line:  python3 -m agents_manager [serve | --once | bench | url | selfcheck | save-terminals | closed-terminal NAME |
                                     forget-terminal NAME lost|closed | wiki-vault]"""

import json
import os
import signal
import sys
import time

from . import config, __version__

USAGE = """Lelelilo Agents Manager %s
  python3 -m agents_manager serve       run the monitor and its web page (default)
  python3 -m agents_manager --once      print one snapshot as JSON and exit
  python3 -m agents_manager bench       time each part of a sample
  python3 -m agents_manager url         print the addresses of the page
  python3 -m agents_manager selfcheck   say which data sources work
  python3 -m agents_manager save-terminals   note the tmux terminals running now, to bring them back after a reboot
  python3 -m agents_manager closed-terminal NAME   one terminal was closed: move it from that list to the closed ones
  python3 -m agents_manager forget-terminal NAME lost|closed   take one terminal off the saved or the closed list
  python3 -m agents_manager wiki-vault  print the wiki's folder (the vault), if one is set up
""" % __version__


def _monitor(persist=False):
    from .sampler import Monitor
    return Monitor(config.load(), persist=persist)


def _warm(mon, seconds=2.5):
    """Run the worker jobs and two samples, so rates and per-agent details are filled in."""
    from .sampler import JOBS
    for name, _, _ in JOBS:
        if name in ("folders", "persist"):
            continue
        try:
            getattr(mon, "_job_" + name)(time.time())
        except Exception as e:
            mon.sources[name] = "error: %s: %s" % (type(e).__name__, e)
    mon.tick()
    time.sleep(seconds)
    for name in ("env", "sessions", "mem", "groups", "codex", "suspects", "scratch", "models", "tokens"):
        try:
            getattr(mon, "_job_" + name)(time.time())
        except Exception as e:
            mon.sources[name] = "error: %s: %s" % (type(e).__name__, e)
    mon.tick()


def cmd_once():
    mon = _monitor()
    _warm(mon)
    json.dump(mon.snapshot, sys.stdout, indent=1)
    sys.stdout.write("\n")
    return 0


def cmd_bench():
    mon = _monitor()
    _warm(mon, 1.0)
    from .sampler import JOBS
    rows = []
    t0 = time.process_time()
    n = 20
    for _ in range(n):
        mon.tick()
    rows.append(("sample (tick)", (time.process_time() - t0) / n * 1000))
    for name, _, _ in JOBS:
        if name in ("folders", "persist", "klog", "gpu", "gpu_procs"):
            continue
        t0 = time.process_time()
        getattr(mon, "_job_" + name)(time.time())
        rows.append(("job " + name, (time.process_time() - t0) * 1000))
    for label, ms in rows:
        print("%-18s %7.2f ms CPU" % (label, ms))
    print("snapshot size      %7d bytes" % len(mon.snapshot_bytes))
    print("resident memory    %7.1f MB" % (mon.snapshot["self"]["rss_b"] / 1048576))
    return 0


def cmd_url():
    from .httpd import page_urls
    cfg = config.load()
    for u in page_urls(cfg):
        print(u)
    return 0


def cmd_selfcheck():
    mon = _monitor()
    _warm(mon, 1.0)
    try:
        mon._job_klog(time.time())
    except Exception as e:
        mon.sources["klog"] = "error: " + type(e).__name__
    bad = 0
    for name, status in sorted(mon.sources.items()):
        ok = status in ("ok", "none running")
        bad += not ok
        print("%-10s %s" % (name, status))
    s = mon.snapshot
    print("agents     %d found" % len(s["agents"]))
    print("drives     %d found" % len(s["disks"]))
    return 1 if bad else 0


def cmd_serve():
    from .httpd import make_server, page_urls
    from .sampler import Monitor
    cfg = config.load()
    mon = Monitor(cfg)
    server = make_server(cfg, mon)
    mon.start()

    def stop(_sig, _frm):
        mon.stop.set()
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    import threading
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 1.0}, name="lam-http", daemon=True).start()
    if sys.stdout.isatty():
        print("Lelelilo Agents Manager is running. Open:")
        for u in page_urls(cfg):
            print("  " + u)
    while not mon.stop.is_set():
        mon.stop.wait(1.0)
    server.shutdown()
    mon.shutdown()
    return mon.exit_code


def cmd_save_terminals():
    """Run by the terminal service when the page asks to save the terminals. Answers the way that service does."""
    from . import saved
    worked, said = saved.save()
    sys.stdout.write("%s %s\n" % ("LAM-OK" if worked else "LAM-ERROR", said))
    return 0 if worked else 1


def cmd_closed_terminal():
    """Run by the terminal service after it closed a terminal at the page's request: that one is not to come
    back by itself, so it moves to the closed terminals, which come back only one by one, when asked.
    Only while the saved list is kept automatically; a list you save by hand changes when you save."""
    from . import saved
    if config.load()["terminal_autosave"] and len(sys.argv) > 2:
        saved.close(sys.argv[2])
    return 0


def cmd_forget_terminal():
    """Run by the terminal service when the page removes one past terminal: off the saved list ("lost", one that
    is not running since a restart) or off the closed one. Answers the way that service does."""
    from . import saved
    name, group = (sys.argv[2:4] + ["", ""])[:2]
    if group not in ("lost", "closed") or not saved.NAME.fullmatch(name):
        sys.stdout.write("LAM-ERROR Unknown request.\n")
        return 1
    if saved.forget(name, saved.PATH if group == "lost" else saved.CLOSED_PATH):
        sys.stdout.write("LAM-OK Removed %s.\n" % name)
        return 0
    sys.stdout.write("LAM-ERROR %s is not on the list any more.\n" % name)
    return 1


def cmd_wiki_vault():
    """The vault's folder, for the terminal service (adding links) and wiki/ingest.sh. Nothing if there is none."""
    path = config.load()["wiki_vault"]
    path = os.path.realpath(os.path.expanduser(path)) if path else ""
    if not path or not os.path.isdir(os.path.join(path, "wiki")):
        return 1
    sys.stdout.write(path + "\n")
    return 0


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "serve"
    table = {"serve": cmd_serve, "--once": cmd_once, "once": cmd_once, "bench": cmd_bench, "url": cmd_url,
             "selfcheck": cmd_selfcheck, "save-terminals": cmd_save_terminals,
             "closed-terminal": cmd_closed_terminal, "forget-terminal": cmd_forget_terminal,
             "wiki-vault": cmd_wiki_vault}
    fn = table.get(cmd)
    if fn is None:
        sys.stdout.write(USAGE)
        return 0 if cmd in ("-h", "--help", "help") else 2
    return fn()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
