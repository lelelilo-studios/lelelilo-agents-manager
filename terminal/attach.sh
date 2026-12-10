#!/usr/bin/env bash
# What the browser terminal may do, and nothing else. ttyd starts this script with words taken from the
# address, so every word is checked here and the address bar cannot be used to start arbitrary programs.
#
#   attach.sh NAME                 join the tmux session NAME (this is the terminal you type in)
#   attach.sh --new NAME           start a tmux session called NAME, in your home folder
#   attach.sh --new NAME project   make the new folder ~/Projects/NAME, start the session there and Claude Code in it
#   attach.sh --rename OLD NEW     give a tmux session another name
#   attach.sh --close NAME         end a tmux session and everything running in it
#   attach.sh --save               note the tmux sessions running now, and the conversation in each
#   attach.sh --restore            start again the noted sessions that are not running, each with its conversation
#   attach.sh --restore NAME lost|closed   start again one of them, or one of the terminals you closed
#   attach.sh --forget NAME lost|closed    take one off the saved list (not running) or off the closed list
#   attach.sh --at-login on|off    whether --restore also runs by itself when you log in to the PC
#   attach.sh --update             start the full update of the PC (updater/update-pc.sh), as a unit of its own
#   attach.sh --wiki-add           put links into the wiki's inbox (sent over this connection) and start the ingest
#   attach.sh --wiki-ingest        start the ingest of the wiki's inbox (wiki/ingest.sh), as a unit of its own
# Rename and close are refused for sessions the Emdash app made: those are Emdash's to rename or end.
#
# The Agents Manager's own server only ever reads. These actions live here, in the terminal service, which is
# the one part that acts on your sessions; the same setting (terminal_type) decides who may reach it.
# The actions answer with one line, "LAM-OK ..." or "LAM-ERROR ...", and leave.
#
# --restore takes no words from the address but which one to start: what it starts comes only from the file
# --save wrote, or from the list of closed terminals the monitor keeps in the same shape (agents_manager/saved.py
# describes them). Every field of those files is checked here before it is used, and the one thing ever typed
# into a session is a fixed line, "claude --resume <conversation id>", into a session this run has just created
# itself. The only other line ever typed is "claude", by --new NAME project, into the session it has just made.

NAME_OK='^[A-Za-z0-9_.-]{1,64}$'                       # a session that can be joined from the page
NEW_NAME_OK='^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$'         # a name we are willing to give one (tmux turns a dot into "_")
ID_OK='^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'      # a Claude Code conversation
MODEL_OK='^[][A-Za-z0-9._:-]{1,48}$'                   # a model name: nothing a shell would read as more than a word
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SAVED="$HOME/.local/state/lelelilo-agents-manager/saved-terminals.tsv"
CLOSED="$HOME/.local/state/lelelilo-agents-manager/closed-terminals.tsv"     # terminals you closed: they come back only one by one
AT_LOGIN="$HOME/.local/state/lelelilo-agents-manager/restore-at-login"      # while this file exists, lelelilo-agents-manager-restore.service acts at login

# ttyd ends the page's connection the moment this script ends, and now and then (about 1 time in 20, measured) it
# does so before it has passed on the line this script printed last. The page then said the terminal service was
# not answering, about something that had been done. So when ttyd is what started this script, it stays a moment
# after its answer. The page hangs up as soon as it has read the answer, and a hang-up ends this script at once,
# so nobody waits for it. Started any other way (the restore at login, by hand) it leaves at once.
by_ttyd() { [[ "$(< "/proc/$PPID/comm")" == ttyd ]] 2>/dev/null; }
stay() { by_ttyd && sleep 2; }
fail() { printf 'LAM-ERROR %s\n' "$1"; stay; exit 1; }
ok() { printf 'LAM-OK %s\n' "$1"; stay; exit 0; }
answered() { local code=$?; stay; exit "$code"; }      # after a program that has printed the answer itself
exists() { tmux has-session -t "=$1" 2>/dev/null; }

# The Emdash app starts tmux sessions of its own, finds them again by name and expects them to be there,
# so those are neither renamed nor closed from here. They are recognised by the name Emdash gives them
# (ending in a dash and ten hex digits), or by an Emdash window being attached to them right now.
is_emdash() {
  [[ "$1" =~ -[0-9a-f]{10}$ ]] && return 0
  local pid step
  for pid in $(tmux list-clients -t "=$1" -F '#{client_pid}' 2>/dev/null); do
    for step in 1 2 3 4 5 6 7 8; do
      pid=$(ps -o ppid= -p "$pid" 2>/dev/null | tr -d ' ')
      [[ "$pid" =~ ^[0-9]+$ ]] && (( pid > 1 )) || break
      [[ "$(ps -o comm= -p "$pid" 2>/dev/null)" =~ ^[Ee]mdash ]] && return 0
    done
  done
  return 1
}

# Start a session. If no tmux server is running yet, this is what starts one, and every terminal from then on
# descends from it. A server started from inside the terminal service would carry the service's limits into
# all of them (no sudo, and no snap programs such as Chromium, Firefox or Blender), and would end, with every
# terminal, whenever the service is restarted. So when this script runs inside a service and has to start the
# server, it asks your login session (systemd) to start it instead, as a small unit of its own. Once a server
# is running, and anywhere else, tmux is simply asked for one more session.
#
# -E, here and where a session is joined: tmux would otherwise copy a few settings (DISPLAY, XAUTHORITY...) from
# whoever creates or joins a session into that session, and drop the ones that program does not have. This
# service is started before the desktop is up and has no DISPLAY, so every terminal made or opened from the page
# lost it, and nothing started in one could open a window. With -E a session keeps what the tmux server has.
in_service() { [[ -n "${LAM_AS_SERVICE:-}" || "$(< /proc/self/cgroup)" == *.service ]]; }      # the variable is for the tests
start_session() {      # NAME FOLDER
  if ! tmux list-sessions > /dev/null 2>&1 && in_service && command -v systemd-run > /dev/null; then
    local same=()      # the server must be the one this script goes on talking to
    [[ -n "${TMUX_TMPDIR:-}" ]] && same=(--setenv="TMUX_TMPDIR=$TMUX_TMPDIR")
    # --expand-environment=no: systemd would otherwise rewrite "${NAME}" and "$$" in the words below, such as the folder.
    systemd-run --user --quiet --collect --expand-environment=no --service-type=forking --unit="lelelilo-agents-manager-tmux-$$" "${same[@]}" -- "$(command -v tmux)" new-session -d -E -s "$1" -c "$2" 2>/dev/null && return 0
  fi
  tmux new-session -d -E -s "$1" -c "$2" 2>/dev/null      # also the way out if systemd would not do it
}

# The wiki of saved links: its inbox, in the vault the Agents Manager's settings name (wiki_vault). Only a real folder of yours.
wiki_inbox() {
  local vault inbox
  if [[ -n "${LAM_WIKI_VAULT:-}" ]]; then vault="$LAM_WIKI_VAULT"      # the tests
  else vault=$(cd "$HERE/.." 2>/dev/null && /usr/bin/python3 -E -s -m agents_manager wiki-vault) || return 1; fi
  inbox="$vault/raw/inbox"
  [[ -d "$inbox" && ! -L "$inbox" && ! -L "$vault/raw" && -O "$inbox" ]] || return 1
  printf '%s\n' "$inbox"
}
# The ingest goes on when the page is closed, so your login session (systemd) starts it as a unit of its own, under a
# fixed name: while one runs, the name is taken and a second one is refused. It takes no words from the address.
start_wiki_ingest() {
  systemd-run --user --quiet --collect --unit=lelelilo-agents-manager-wiki-ingest --slice=background.slice --expand-environment=no --description="Lelelilo Agents Manager: wiki ingest" -- "${HERE%/*}/wiki/ingest.sh" < /dev/null > /dev/null 2>&1
}

# Is this conversation open in a terminal right now? Claude Code keeps one small file per running process.
conversation_open() {
  local f pid comm
  for f in "$HOME"/.claude/sessions/*.json; do
    [[ -f "$f" ]] || continue
    grep -q -F -- "\"$1\"" "$f" 2>/dev/null || continue
    pid="${f##*/}"; pid="${pid%.json}"
    [[ "$pid" =~ ^[0-9]+$ && -r "/proc/$pid/comm" ]] || continue
    comm=""; read -r comm < "/proc/$pid/comm" || true
    [[ "$comm" == "claude" ]] && return 0
  done
  return 1
}

# Start again, from FILE (the saved list or the closed one), the terminals in it that are not running, each with
# its conversation; or, given ONLY, that one terminal. Answers in started, open (already running), skipped,
# damaged, found (ONLY was in the file) and came (the name it came back under), and returns 2 when there is no
# file of ours, 3 when it is not one. A single terminal whose name is taken by a running one comes back under
# the first free name after it (NAME-2, NAME-3...): still a session this run creates itself.
restore_rows() {      # FILE [ONLY]
  local file="$1" only="${2:-}" magic version when rest name id model folder line free n
  started=0; open=0; rows=0; damaged=0; skipped=""; begun=" "; found=0; came=""
  [[ -f "$file" && ! -L "$file" && -O "$file" ]] || return 2
  {
    IFS=$'\t' read -r magic version when rest || return 3
    # (A list saved before the app was renamed carries the earlier marker: it is the same file, and still read.)
    [[ ( "$magic" == "lam-saved-terminals" || "$magic" == "pch-saved-terminals" ) && "$version" == "1" && "$when" =~ ^[0-9]{1,12}$ && -z "$rest" ]] || return 3
    while IFS=$'\t' read -r name id model folder rest || [[ -n "$name" ]]; do      # "||": a last line without a line break counts too
      (( ++rows > 32 )) && break
      (( found )) && break                          # the one asked for is done
      if [[ -n "$rest" || ! "$name" =~ $NEW_NAME_OK || "$name" =~ -[0-9a-f]{10}$ ]] ||
         [[ "$id" != "-" && ! "$id" =~ $ID_OK ]] || [[ "$model" != "-" && ! "$model" =~ $MODEL_OK ]] ||
         [[ "$folder" != /* || "$folder" == *"#"* || "$folder" =~ [[:cntrl:]] || ${#folder} -gt 1024 ]]; then
        damaged=$((damaged + 1)); continue
      fi
      if [[ -n "$only" ]]; then [[ "$name" == "$only" ]] || continue; found=1; fi
      # A conversation is opened once: not if it is open somewhere already, nor twice by this run.
      if [[ "$id" != "-" ]] && { conversation_open "$id" || [[ "$begun" == *" $id "* ]]; }; then open=$((open + 1)); continue; fi
      if exists "$name" < /dev/null; then          # never type into a session this run did not create
        if [[ -n "$only" && "$id" != "-" ]]; then
          free=""
          for n in 2 3 4 5 6 7 8 9; do
            [[ "$name-$n" =~ $NEW_NAME_OK ]] && ! exists "$name-$n" < /dev/null && { free="$name-$n"; break; }
          done
          [[ -n "$free" ]] || { skip "$name (the name is in use)"; continue; }
          name="$free"
        else
          if [[ "$id" == "-" ]]; then open=$((open + 1)); else skip "$name (the name is in use)"; fi
          continue
        fi
      fi
      [[ -d "$folder" ]] || { skip "$name (its folder is gone)"; continue; }
      start_session "$name" "$folder" < /dev/null || { skip "$name (tmux could not start it)"; continue; }
      if [[ "$id" != "-" ]]; then
        line="claude --resume $id"
        [[ "$model" != "-" ]] && line+=" --model '$model'"
        if ! tmux send-keys -t "=$name:" -l -- "$line" < /dev/null 2>/dev/null ||
           ! tmux send-keys -t "=$name:" Enter < /dev/null 2>/dev/null; then
          tmux kill-session -t "=$name" < /dev/null 2>/dev/null      # leave nothing half-started, so trying again is clean
          skip "$name (the conversation could not be started)"; continue
        fi
      fi
      started=$((started + 1)); begun+="$id "; came="$name"
    done
  } < "$file"
  return 0
}
skip() { skipped+="${skipped:+, }$1"; }

case "${1:-}" in
  --save)
    cd "$HERE/.." 2>/dev/null || fail "The Agents Manager's own folder was not found."
    /usr/bin/python3 -E -s -m agents_manager save-terminals; answered
    ;;
  --restore)
    if [[ $# -eq 1 ]]; then
      restore_rows "$SAVED"
      case $? in
        2) fail "Nothing is saved yet. Save the terminals first, from Settings." ;;
        3) fail "The saved file is damaged." ;;
      esac
      more=""
      [[ -n "$skipped" ]] && more+=" Not started: $skipped."
      (( damaged > 0 )) && more+=" Damaged entries ignored: $damaged."
      if (( started == 0 && open == 0 )); then
        [[ -n "$more" ]] && fail "Nothing was started.$more"
        fail "The saved file has no terminals in it."
      fi
      said="$started started"
      (( open > 0 )) && said+=", $open already open"
      ok "$said.$more"
    fi
    one="${2:-}"; group="${3:-}"
    [[ $# -eq 3 && "$one" =~ $NEW_NAME_OK && ( "$group" == "lost" || "$group" == "closed" ) ]] || fail "Unknown request."
    if [[ "$group" == "lost" ]]; then restore_rows "$SAVED" "$one"; else restore_rows "$CLOSED" "$one"; fi
    (( $? == 3 )) && fail "The list is damaged."
    (( found )) || fail "$one is not on the list any more."
    [[ -n "$skipped" ]] && fail "Not started: $skipped."
    (( open > 0 )) && ok "$one is already open."
    [[ "$came" == "$one" ]] && ok "Started $one."
    ok "Started as $came: a terminal called $one is open."
    ;;
  --forget)
    one="${2:-}"; group="${3:-}"
    [[ $# -eq 3 && "$one" =~ $NEW_NAME_OK && ( "$group" == "lost" || "$group" == "closed" ) ]] || fail "Unknown request."
    [[ "$group" == "lost" ]] && exists "$one" && fail "$one is running. A terminal that is open stays saved."
    cd "$HERE/.." 2>/dev/null || fail "The Agents Manager's own folder was not found."
    /usr/bin/python3 -E -s -m agents_manager forget-terminal "$one" "$group"; answered
    ;;
  --new)
    name="${2:-}"; how="${3:-}"
    [[ $# -le 2 || ( $# -eq 3 && "$how" == "project" ) ]] || fail "Unknown request."
    [[ "$name" =~ $NEW_NAME_OK ]] || fail "Use letters, digits, dashes and underscores (up to 64), starting with a letter or digit. tmux does not keep dots in names."
    exists "$name" && fail "There is already a terminal called \"$name\"."
    if [[ -z "$how" ]]; then
      start_session "$name" "$HOME" || fail "tmux could not start the terminal."
      ok "$name"
    fi
    # A project: a new folder of its own in ~/Projects, named like the terminal, with Claude Code started in it.
    # The folder must be new. An existing one is never used, so a second agent is not started by mistake in a
    # project where one may already be at work. The name has no slash and no dot, so it stays inside Projects.
    projects="$HOME/Projects"
    [[ -d "$projects" && ! -L "$projects" ]] || fail "There is no Projects folder in your home folder."
    folder="$projects/$name"
    [[ -e "$folder" || -L "$folder" ]] && fail "There is already a folder called \"$name\" in Projects. Choose another name, or untick the box."
    mkdir -- "$folder" 2>/dev/null || fail "The folder ~/Projects/$name could not be made."
    if ! start_session "$name" "$folder"; then
      rmdir -- "$folder" 2>/dev/null      # leave nothing half-made, so trying again is clean
      fail "tmux could not start the terminal."
    fi
    if ! tmux send-keys -t "=$name:" -l -- "claude" 2>/dev/null || ! tmux send-keys -t "=$name:" Enter 2>/dev/null; then
      tmux kill-session -t "=$name" 2>/dev/null
      rmdir -- "$folder" 2>/dev/null
      fail "Claude Code could not be started in the new terminal."
    fi
    ok "$name"
    ;;
  --rename)
    old="${2:-}"; new="${3:-}"
    [[ "$old" =~ $NAME_OK ]] && exists "$old" || fail "That terminal is no longer running."
    [[ "$new" =~ $NEW_NAME_OK ]] || fail "Use letters, digits, dashes and underscores (up to 64), starting with a letter or digit. tmux does not keep dots in names."
    is_emdash "$old" && fail "This terminal belongs to Emdash, which finds it by its name. It cannot be renamed."
    [[ "$new" == "$old" ]] && ok "$new"
    exists "$new" && fail "There is already a terminal called \"$new\"."
    tmux rename-session -t "=$old" "$new" 2>/dev/null || fail "tmux could not rename the terminal."
    ok "$new"
    ;;
  --close)
    name="${2:-}"
    [[ "$name" =~ $NAME_OK ]] && exists "$name" || fail "That terminal is no longer running."
    is_emdash "$name" && fail "This terminal belongs to Emdash. Close it from Emdash."
    tmux kill-session -t "=$name" 2>/dev/null || fail "tmux could not close the terminal."
    # Closed here is closed on purpose: it moves off the saved list to the closed ones, so that Restore all and
    # the restore at login do not bring it back, while the page can still bring it back by itself.
    (cd "$HERE/.." 2>/dev/null && /usr/bin/python3 -E -s -m agents_manager closed-terminal "$name") > /dev/null 2>&1 || true
    ok "$name"
    ;;
  --at-login)
    # Only a marker is made or removed. What runs at login is lelelilo-agents-manager-restore.service, and all it runs is
    # this script with --restore.
    case "${2:-}" in
      on) mkdir -p "${AT_LOGIN%/*}" 2>/dev/null && : > "$AT_LOGIN" || fail "The setting could not be written."; ok "on" ;;
      off) rm -f -- "$AT_LOGIN" 2>/dev/null || fail "The setting could not be written."; ok "off" ;;
      *) fail "Unknown request." ;;
    esac
    ;;
  --update)
    # The update needs sudo, which this service cannot give, and must go on when the page that asked is closed.
    # So your login session (systemd) starts it as a unit of its own, under a fixed name: while one runs, the
    # name is taken and a second one is refused. It takes no words from the address.
    [[ $# -eq 1 ]] || fail "Unknown request."
    systemd-run --user --quiet --collect --unit=lelelilo-agents-manager-update --slice=background.slice --expand-environment=no --description="Lelelilo Agents Manager: full update" -- "${HERE%/*}/updater/update-pc.sh" < /dev/null > /dev/null 2>&1 && ok "started"
    systemctl --user is-active --quiet lelelilo-agents-manager-update.service && fail "An update is already running."
    fail "The update could not be started."
    ;;
  --wiki-add)
    # Links are too long for the address, so the page sends them over this connection, one per line and an empty
    # line at the end, once this script says it is ready. Each line is checked here: a link (http or https) and,
    # after it, your note on it. They go into the vault's inbox as one new file, which tools/wiki.py reads.
    [[ $# -eq 1 ]] || fail "Unknown request."
    inbox=$(wiki_inbox) || fail "The wiki is not set up on this PC."
    stty raw -echo 2>/dev/null      # what the page sends is taken as it is, and not shown back
    echo "LAM-READY"
    links=(); ended=0
    while IFS= read -r -t 20 entry; do
      entry="${entry%$'\r'}"
      [[ -z "$entry" ]] && { ended=1; break; }
      (( ${#links[@]} < 50 )) || fail "At most 50 links at a time."
      (( ${#entry} <= 600 )) || fail "A line is too long: 600 characters at most."
      [[ "$entry" =~ ^https?://[^[:space:]]+([[:space:]].*)?$ && ! "$entry" =~ [[:cntrl:]] ]] || fail "Each line must start with a link (http:// or https://)."
      links+=("$entry")
    done
    (( ended )) || fail "The links did not all arrive. Try again."
    (( ${#links[@]} )) || fail "No links were sent."
    tmp="$inbox/.lam-$$.tmp"      # tools/wiki.py skips hidden files, so it never reads one half-written
    { printf '%s\n' "${links[@]}" > "$tmp" && mv -f -- "$tmp" "$inbox/lam-$(date +%Y%m%d-%H%M%S)-$$.md"; } 2>/dev/null || fail "The links could not be saved in the wiki's inbox."
    said="${#links[@]} link"; (( ${#links[@]} > 1 )) && said+="s"
    start_wiki_ingest && ok "$said added; processing started."
    systemctl --user is-active --quiet lelelilo-agents-manager-wiki-ingest.service && ok "$said added; the run in progress picks them up next."
    ok "$said added, but processing could not be started. Try Process now."
    ;;
  --wiki-ingest)
    [[ $# -eq 1 ]] || fail "Unknown request."
    wiki_inbox > /dev/null || fail "The wiki is not set up on this PC."
    start_wiki_ingest && ok "Processing started."
    systemctl --user is-active --quiet lelelilo-agents-manager-wiki-ingest.service && fail "Links are already being processed."
    fail "Processing could not be started."
    ;;
  --*)
    fail "Unknown request."
    ;;
esac

name="${1:-}"
if [[ ! "$name" =~ $NAME_OK ]] || ! exists "$name"; then
  echo "Lelelilo Agents Manager: terminal"
  echo
  if [[ -n "$name" ]]; then echo "There is no tmux session named \"$name\"."; else echo "No session was chosen."; fi
  echo "Sessions running now:"
  tmux list-sessions -F '  #{session_name}' 2>/dev/null || echo "  (none)"
  echo
  echo "Open one from the Agents Manager page (the keyboard button next to an agent)."
  sleep 20
  exit 1
fi
# -u: the page's terminal always speaks UTF-8, whatever language this service was started with
exec tmux -u attach-session -E -t "=$name"
