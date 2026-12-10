"""Defaults plus an optional overlay from ~/.config/lelelilo-agents-manager/config.toml."""

import os

GB = 1 << 30
CONFIG_PATH = os.path.expanduser("~/.config/lelelilo-agents-manager/config.toml")
STATE_DIR = os.path.expanduser("~/.local/state/lelelilo-agents-manager")
# The saved terminals come back at login while this file exists (the page's switch makes and removes it, through
# the terminal service), and only if the unit that does it is installed (install-terminal.sh).
AT_LOGIN_FLAG = STATE_DIR + "/restore-at-login"
AT_LOGIN_UNIT = os.path.expanduser("~/.config/systemd/user/lelelilo-agents-manager-restore.service")

DEFAULTS = {
    "port": 7780,
    # "lan": this PC plus devices on the connected home network. "local": this PC only.
    "listen": "lan",
    # Other names devices reach this PC by (for example from a home DNS server), such as "my-pc.lan".
    # The page answers only to these, localhost, this PC's own name and its addresses.
    "host_names": [],
    # A code other devices must enter once. This PC never needs it.
    "access_code": "",
    # What the code protects on other devices: "terminals" (the dashboard stays open) or "page" (everything).
    "protect": "terminals",
    # tmux sessions. "local" = this PC only, "lan" = other devices on the home network too, "off" = nowhere.
    # If access_code is set, other devices must enter it first; if it is empty they get straight in.
    "terminal_view": "local",        # watching a session's screen (read-only)
    "terminal_type": "local",        # typing in a session; starting, renaming, closing one (needs install-terminal.sh)
    # Keep the saved terminals in step with the ones that are open, without pressing Save.
    "terminal_autosave": True,
    # Where the terminal service listens. Empty = a private socket in your login session's runtime folder.
    "terminal_socket": "",
    # Folders whose sub-folders are projects; build folders inside them are watched.
    "project_dirs": ["~/Projects", "~/emdash/worktrees"],
    # Extra folders to size (in addition to the built-in watch list).
    "watch_extra": [],
    # Program names that are never reported as leftovers.
    "ignore_leftovers": [],
    # Lelelilo HQ, an office of pillow agents drawn from the agents on this PC: the company's folder (its sub-folders
    # are its departments), and where the HQ page is installed (its project's `cargo xtask install`). At /hq/.
    # Empty = no HQ link.
    "hq_root": "",
    "hq_web": "",
    # The wiki of saved links (an Obsidian vault: a folder with wiki/, raw/, index.md and log.md), at /wiki/.
    # Empty = no wiki.
    "wiki_vault": "",
    # (warning, critical). "below" rules fire when the value drops under the number.
    "thresholds": {
        "main_disk_free_gb": [30, 12],
        "other_disk_free_pct": [5, 2],
        "disk_eta_hours": [48, 8],
        "disk_drop_gb_10min": [5, 15],
        "crash_dumps_gb": [2, 20],
        "mem_available_gb": [3, 1.5],
        "mem_pressure_pct": [15, 35],
        "swap_used_pct": [50, 80],
        "ram_files_gb": [4, 10],
        "cpu_wait_pct": [25, 50],
        "vram_used_pct": [90, 97],
        "gpu_oom_15min": [1, 20],
        "cpu_temp_c": [85, 92],
        "gpu_temp_c": [83, 88],
        "ssd_temp_c": [70, 80],
        "coolant_temp_c": [45, 55],
        "leftover_cores": [0, 1.0],
        "leftover_mem_gb": [0, 4],
        "leftover_vram_gb": [0, 2],
        "idle_agent_cores": [1.0, 0],
    },
}


def _number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _fits(default, value):
    """Is `value` the kind of thing `default` is, all the way down? A value of the wrong kind is not noticed
    here but where it is used, on every refresh: a list of folders holding a number, or a (warning, critical)
    pair with one number in it, stopped the page from refreshing without a word."""
    if isinstance(default, bool):
        return isinstance(value, bool)
    if _number(default):
        return _number(value)
    if isinstance(default, str):
        return isinstance(value, str)
    if isinstance(default, list):
        if default and all(_number(x) for x in default):                   # a (warning, critical) pair
            return isinstance(value, list) and len(value) == len(default) and all(_number(x) for x in value)
        return isinstance(value, list) and all(isinstance(x, str) for x in value)
    return False


def _merge(base, over, bad=None, prefix=""):
    """`base` with the values of `over` that fit. The names of those that do not are added to `bad`."""
    out = dict(base)
    for k, v in over.items():
        if k not in base:
            continue  # unknown keys are ignored rather than trusted
        if isinstance(base[k], dict):
            if isinstance(v, dict):
                out[k] = _merge(base[k], v, bad, prefix + k + ".")
            elif bad is not None:
                bad.append(prefix + k)
        elif _fits(base[k], v):
            out[k] = v
        elif bad is not None:
            bad.append(prefix + k)
    return out


def load(path=CONFIG_PATH):
    cfg = _merge(DEFAULTS, {})
    bad = []                  # settings that were not understood: each falls back, and the page says which
    if os.path.isfile(path):
        import tomllib  # imported only when a config file exists
        try:
            with open(path, "rb") as f:
                cfg = _merge(DEFAULTS, tomllib.load(f), bad)
        except (OSError, tomllib.TOMLDecodeError) as e:
            cfg["config_error"] = ("could not be read, so every default is used (%s)" % e)[:200]
    cfg["project_dirs"] = [os.path.expanduser(p) for p in cfg["project_dirs"]]
    cfg["watch_extra"] = [os.path.expanduser(p) for p in cfg["watch_extra"]]
    if not (isinstance(cfg["port"], int) and 0 < cfg["port"] < 65536):
        cfg["port"] = DEFAULTS["port"]
        bad.append("port")
    if cfg["listen"] not in ("lan", "local"):
        cfg["listen"] = "local"
        bad.append("listen")
    if cfg["protect"] not in ("terminals", "page"):
        cfg["protect"] = "page"                       # when in doubt, protect more
        bad.append("protect")
    for key in ("terminal_view", "terminal_type"):
        if cfg[key] not in ("local", "lan", "off"):
            cfg[key] = "local"
            bad.append(key)
    if bad:
        names = sorted(set(bad))
        cfg["config_error"] = ("not understood, so the default (or the safer choice) is used for: "
                               + ", ".join(names[:12]) + (" and %d more" % (len(names) - 12) if len(names) > 12 else ""))[:240]
    if not cfg["terminal_socket"]:
        runtime = os.environ.get("XDG_RUNTIME_DIR") or "/run/user/%d" % os.getuid()
        cfg["terminal_socket"] = runtime + "/lelelilo-agents-manager-ttyd.sock"
    return cfg
