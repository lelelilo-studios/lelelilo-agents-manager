#!/usr/bin/env bash
# The one-time move from "PC Health" to "Lelelilo Agents Manager", for a PC where the app was installed under
# its earlier name. Run it as yourself (not root), from the new folder:
#
#   tools/migrate-from-pc-health.sh                 do it
#   tools/migrate-from-pc-health.sh --check         only say what was found and whether anything stands in the way
#   tools/migrate-from-pc-health.sh --backup DIR    do it, and keep the copies of what it replaces in DIR
#   tools/migrate-from-pc-health.sh --undo DIR      put everything back from the copies a run kept in DIR
#
# What it does, in this order:
#   1. Checks, changing nothing: no update and no wiki ingest is running; your tmux server does not live inside
#      the terminal service (if it did, stopping that service would close every terminal); the new app reads
#      your saved terminals, closed terminals and history; nothing of the new name is there yet.
#   2. Stops the two old services, by their exact names. tmux and every agent in it keep running.
#   3. Copies your settings and state into the backup folder, then moves them to the new names.
#   4. Moves the old unit files and the applications-menu entry into the backup folder.
#   5. Installs and starts the new services from this folder (install.sh, and install-terminal.sh if the
#      terminal service was installed before).
#   6. Checks the result: the page answers, the lists have the rows they had, the tmux server is the same
#      process, "bring terminals back at login" is as it was.
#
# The page is away for about half a minute. Nothing is deleted: what is replaced ends up in the backup folder,
# and --undo puts it back. It never uses sudo. If the full update's root helper is installed under the old
# name, the last lines say which one command (with sudo) replaces it.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OLD=pc-health
NEW=lelelilo-agents-manager
UNITS="$HOME/.config/systemd/user"
APPS="$HOME/.local/share/applications"
OLD_CFG="$HOME/.config/$OLD";         NEW_CFG="$HOME/.config/$NEW"
OLD_STATE="$HOME/.local/state/$OLD";  NEW_STATE="$HOME/.local/state/$NEW"
OLD_UNITS=("$OLD.service" "$OLD-terminal.service" "$OLD-restore.service" "$OLD-notify.service")
OLD_HELPER=/usr/local/sbin/pc-health-update-system
PROC="${LAM_MIGRATE_PROC:-/proc}"                     # (the variable is for the tests)

say() { printf '%s\n' "$*"; }
refuse() { printf 'Nothing was changed: %s\n' "$*" >&2; exit 1; }
sc() { systemctl --user "$@"; }

mode=go; BACKUP=""
while (( $# )); do
  case "$1" in
    --check) mode=check ;;
    --undo) mode=undo; BACKUP="${2:-}"; shift || true ;;
    --backup) BACKUP="${2:-}"; shift || true ;;
    *) say "usage: $0 [--check | --backup DIR | --undo DIR]"; exit 2 ;;
  esac
  shift || true
done
[[ $EUID -ne 0 ]] || refuse "run me as yourself, not as root (these are your own services and files)."
[[ -f "$HERE/agents_manager/__main__.py" && -f "$HERE/install.sh" ]] || refuse "$HERE is not the Agents Manager's folder."

# ---- what the app itself reads from a file --------------------------------------------------------------------

rows() {      # FILE -> how many terminals the new app reads from a saved or closed list: a number, "-" (no file) or "?" (not understood)
  (cd "$HERE" && python3 -E -s - "$1" <<'PY'
import sys
from agents_manager import saved
try:
    with open(sys.argv[1], "rb") as f:
        raw = f.read()
except OSError:
    print("-")
else:
    got = saved.parse(raw)
    print("?" if got is None else len(got["rows"]))
PY
  )
}
trends() {    # FILE -> how many trend lines the new app reads from the history file: a number, "-" or "?"
  (cd "$HERE" && python3 -E -s - "$1" <<'PY'
import sys
from agents_manager import history
try:
    with open(sys.argv[1], "rb") as f:
        raw = f.read()
except OSError:
    print("-")
else:
    n = history.History().load(raw)
    print(n if n or not raw else "?")
PY
  )
}
answers() {   # URL -> 0 once the page's data is served there (tried for 40 seconds)
  python3 -E -s - "$1" <<'PY'
import json, sys, time, urllib.request
url, end = sys.argv[1].rstrip("/") + "/api/snapshot", time.time() + 40
while True:
    try:
        with urllib.request.urlopen(url, timeout=3) as r:
            json.loads(r.read())
        break
    except Exception as e:
        if time.time() > end:
            print("%s: %s" % (url, e))
            raise SystemExit(1)
        time.sleep(1)
PY
}
tmux_servers() {      # the PIDs of your tmux servers, on one line
  local pids
  if [[ -n "${LAM_MIGRATE_TMUX_PIDS+x}" ]]; then pids="$LAM_MIGRATE_TMUX_PIDS"      # (for the tests)
  else pids=$(pgrep -u "$(id -u)" -x 'tmux: server' | sort -n | tr '\n' ' ' || true); fi
  say "${pids% }"
}
dock() {      # FROM TO: a pin in the dock follows the menu entry's new name
  command -v gsettings > /dev/null || return 0
  local now
  now=$(gsettings get org.gnome.shell favorite-apps 2>/dev/null) || return 0
  [[ "$now" == *"'$1'"* ]] || return 0
  gsettings set org.gnome.shell favorite-apps "${now//"'$1'"/"'$2'"}" 2>/dev/null || true
}

# ---- undo -----------------------------------------------------------------------------------------------------

if [[ $mode == undo ]]; then
  [[ -n "$BACKUP" && -f "$BACKUP/what-was.txt" ]] || refuse "give me the backup folder a run made (it holds what-was.txt)."
  was() { sed -n "s/^$1=//p" "$BACKUP/what-was.txt"; }
  after="$BACKUP/after-$(date +%Y%m%d-%H%M%S)"
  mkdir -p "$after/units"
  say "Stopping the new services..."
  sc stop "$NEW.service" "$NEW-terminal.service" 2>/dev/null || true
  sc disable "$NEW.service" "$NEW-terminal.service" "$NEW-restore.service" 2>/dev/null || true
  for f in "$UNITS/$NEW.service" "$UNITS/$NEW-terminal.service" "$UNITS/$NEW-restore.service"; do
    [[ -e "$f" ]] && mv -- "$f" "$after/units/"
  done
  [[ -e "$APPS/$NEW.desktop" ]] && mv -- "$APPS/$NEW.desktop" "$after/"
  [[ -e "$NEW_CFG" ]] && mv -- "$NEW_CFG" "$after/config"
  [[ -e "$NEW_STATE" ]] && mv -- "$NEW_STATE" "$after/state"
  [[ -d "$BACKUP/config" && ! -e "$OLD_CFG" ]] && cp -a -- "$BACKUP/config" "$OLD_CFG"
  [[ -d "$BACKUP/state" && ! -e "$OLD_STATE" ]] && cp -a -- "$BACKUP/state" "$OLD_STATE"
  mkdir -p "$UNITS" "$APPS"
  for f in "$BACKUP"/units/*.service; do [[ -e "$f" ]] && cp -a -- "$f" "$UNITS/"; done
  [[ -e "$BACKUP/$OLD.desktop" ]] && cp -a -- "$BACKUP/$OLD.desktop" "$APPS/"
  sc daemon-reload
  enabled=$(was enabled); active=$(was active)
  # shellcheck disable=SC2086
  [[ -n "$enabled" ]] && sc enable $enabled
  # shellcheck disable=SC2086
  [[ -n "$active" ]] && sc start $active
  [[ "$(was pinned)" == 1 ]] && dock "$NEW.desktop" "$OLD.desktop"
  say "Put back as it was. What the new app had written meanwhile is kept in $after"
  exit 0
fi

# ---- 1. checks: nothing is changed here -----------------------------------------------------------------------

found=()
for u in "${OLD_UNITS[@]}"; do [[ -e "$UNITS/$u" ]] && found+=("$u"); done
if (( ${#found[@]} == 0 )) && [[ ! -e "$OLD_CFG" && ! -e "$OLD_STATE" && ! -e "$APPS/$OLD.desktop" ]]; then
  say "Nothing of PC Health was found here, so there is nothing to move. To install: ./install.sh"
  exit 0
fi
for d in "$NEW_CFG" "$NEW_STATE"; do
  [[ ! -e "$d" ]] || rmdir -- "$d" 2>/dev/null || refuse "$d is there already, with files in it. I will not mix two sets; move it away first."
done
for u in "$NEW.service" "$NEW-terminal.service" "$NEW-restore.service"; do
  [[ ! -e "$UNITS/$u" ]] || refuse "$UNITS/$u is there already: the new app seems to be installed. (To go back: --undo with the backup folder.)"
done
for u in "$OLD-update.service" "$OLD-wiki-ingest.service"; do
  sc is-active --quiet "$u" && refuse "$u is running. Wait until it has finished, then run me again."
done
servers=$(tmux_servers)
for pid in $servers; do
  group=$(cat "$PROC/$pid/cgroup" 2>/dev/null || true)
  [[ "$group" != *"/$OLD-terminal.service"* ]] || refuse "your tmux server ($pid) runs inside $OLD-terminal.service, so stopping that service would close every terminal. Close your terminals yourself first, or restart the PC, then run me again."
done
saved_rows=$(rows "$OLD_STATE/saved-terminals.tsv"); closed_rows=$(rows "$OLD_STATE/closed-terminals.tsv"); trend_lines=$(trends "$OLD_STATE/history.bin")
[[ "$saved_rows" != "?" ]] || refuse "the new app does not understand $OLD_STATE/saved-terminals.tsv."
[[ "$closed_rows" != "?" ]] || refuse "the new app does not understand $OLD_STATE/closed-terminals.tsv."
[[ "$trend_lines" != "?" ]] || refuse "the new app does not understand $OLD_STATE/history.bin."
enabled=(); active=()
for u in "${found[@]}"; do
  sc is-enabled --quiet "$u" 2>/dev/null && enabled+=("$u")
  sc is-active --quiet "$u" 2>/dev/null && active+=("$u")
done
marker=0; [[ -e "$OLD_STATE/restore-at-login" ]] && marker=1
with_terminal=0; [[ -e "$UNITS/$OLD-terminal.service" ]] && with_terminal=1
pinned=0
if command -v gsettings > /dev/null && [[ "$(gsettings get org.gnome.shell favorite-apps 2>/dev/null)" == *"'$OLD.desktop'"* ]]; then pinned=1; fi

say "Found of PC Health:"
say "  unit files:            ${found[*]:-none}"
say "  starting at login:     ${enabled[*]:-none}"
say "  running now:           ${active[*]:-none}"
say "  settings:              $([[ -e "$OLD_CFG" ]] && echo "$OLD_CFG" || echo none)"
say "  state:                 $([[ -e "$OLD_STATE" ]] && echo "$OLD_STATE" || echo none)"
say "  saved terminals:       $saved_rows      closed terminals: $closed_rows      trend lines: $trend_lines"
say "  terminals back at login: $( ((marker)) && echo on || echo off)"
say "  tmux server:           ${servers:-none running}"
if [[ $mode == check ]]; then
  say "Nothing stands in the way. Run me without --check to move to $NEW."
  exit 0
fi

# ---- 2. stop the old services ---------------------------------------------------------------------------------

[[ -n "$BACKUP" ]] || BACKUP="$HOME/.local/state/$OLD-backup-$(date +%Y%m%d-%H%M%S)"
[[ ! -e "$BACKUP" ]] || rmdir -- "$BACKUP" 2>/dev/null || refuse "$BACKUP is there already, with files in it. Name another folder with --backup."
mkdir -p -- "$BACKUP/units"
chmod 700 -- "$BACKUP"
BACKUP="$(cd "$BACKUP" && pwd)"
{
  say "enabled=${enabled[*]:-}"
  say "active=${active[*]:-}"
  say "marker=$marker"
  say "pinned=$pinned"
  say "saved_rows=$saved_rows"
  say "closed_rows=$closed_rows"
  say "tmux=$servers"
  say "when=$(date '+%Y-%m-%d %H:%M:%S')"
} > "$BACKUP/what-was.txt"
trap 'say ""; say "Stopped half way. To put everything back as it was:  $0 --undo $BACKUP" >&2' ERR

say ""
say "Stopping PC Health..."
# Exact names, never a pattern: the unit your tmux server runs in begins with the same letters.
sc stop "$OLD.service" "$OLD-terminal.service" 2>/dev/null || true
(( ${#enabled[@]} )) && sc disable "${enabled[@]}" > /dev/null 2>&1

# ---- 3. settings and state: a copy stays, the originals move ---------------------------------------------------

[[ -e "$OLD_CFG" ]] && cp -a -- "$OLD_CFG" "$BACKUP/config"
[[ -e "$OLD_STATE" ]] && cp -a -- "$OLD_STATE" "$BACKUP/state"
[[ -e "$OLD_CFG" ]] && mv -- "$OLD_CFG" "$NEW_CFG"
[[ -e "$OLD_STATE" ]] && mv -- "$OLD_STATE" "$NEW_STATE"
# The settings file's own first lines name the app, its folder and the service to restart: the words there that
# would now be wrong. Only in comment lines; no setting is touched.
if [[ -f "$NEW_CFG/config.toml" && ! -L "$NEW_CFG/config.toml" ]]; then
  sed -i -e "/^#/s|systemctl --user restart $OLD\$|systemctl --user restart $NEW|" -e "/^#/s|~/.config/$OLD/|~/.config/$NEW/|g" \
         -e "1s|^# PC Health settings|# Lelelilo Agents Manager settings|" "$NEW_CFG/config.toml"
fi
for pair in "saved-terminals.tsv:$saved_rows" "closed-terminals.tsv:$closed_rows"; do
  now=$(rows "$NEW_STATE/${pair%%:*}")
  [[ "$now" == "$(rows "$BACKUP/state/${pair%%:*}")" ]] || { say "${pair%%:*} reads differently after the move ($now)." >&2; false; }
done
old_socket="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/$OLD-ttyd.sock"
[[ -S "$old_socket" ]] && rm -f -- "$old_socket"                    # the stopped terminal service's socket: nothing listens on it

# ---- 4. the old unit files and menu entry go to the backup folder ----------------------------------------------

for u in "${found[@]}"; do mv -- "$UNITS/$u" "$BACKUP/units/"; done
[[ -e "$APPS/$OLD.desktop" ]] && mv -- "$APPS/$OLD.desktop" "$BACKUP/"
sc daemon-reload

# ---- 5. the new services --------------------------------------------------------------------------------------

say "Installing Lelelilo Agents Manager from $HERE..."
"$HERE/install.sh" > "$BACKUP/install.log" 2>&1
if (( with_terminal )); then
  "$HERE/install-terminal.sh" >> "$BACKUP/install.log" 2>&1
  # install-terminal.sh sets up "bring the terminals back at login" as well. It stays as it was here.
  [[ " ${enabled[*]:-} " == *" $OLD-restore.service "* ]] || sc disable "$NEW-restore.service" > /dev/null 2>&1 || true
fi
(( pinned )) && dock "$OLD.desktop" "$NEW.desktop"

# ---- 6. is everything as it was? ------------------------------------------------------------------------------

url=$(cd "$HERE" && python3 -E -s -m agents_manager url | head -n 1)
answers "$url" || { say "The page does not answer at $url. See: journalctl --user -u $NEW -n 30" >&2; false; }
problems=()
[[ "$(tmux_servers)" == "$servers" ]] || problems+=("the tmux servers running are not the same as before (before: ${servers:-none}, now: $(tmux_servers))")
now_marker=0; [[ -e "$NEW_STATE/restore-at-login" ]] && now_marker=1
(( now_marker == marker )) || problems+=("\"bring terminals back at login\" changed")
[[ "$(trends "$NEW_STATE/history.bin")" != "?" ]] || problems+=("the history file is not understood")
for u in "${OLD_UNITS[@]}"; do [[ ! -e "$UNITS/$u" ]] || problems+=("$UNITS/$u is still there"); done
trap - ERR
say ""
if (( ${#problems[@]} )); then
  say "Moved, but check this:"
  for p in "${problems[@]}"; do say "  - $p"; done
  say "To put everything back as it was:  $0 --undo $BACKUP"
  exit 1
fi
say "Done. Lelelilo Agents Manager is running at $url"
say "  saved terminals: $saved_rows, closed terminals: $closed_rows, trend lines: $trend_lines: all as before."
say "  tmux server: ${servers:-none running} (untouched)."
say "  What was replaced is kept in $BACKUP"
say "  To go back:  $0 --undo $BACKUP"
if [[ -e "$OLD_HELPER" ]]; then
  say ""
  say "One step is yours. The full update's root helper is still installed under the old name; this replaces it:"
  say "  sudo $HERE/install-updater.sh"
fi
