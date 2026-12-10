#!/bin/bash
# Full update of this PC, then a clean-up.
#
#   update-pc.sh             update everything (the "Update PC" button in the Agents Manager runs this)
#   update-pc.sh --dry-run   show what would be done; changes nothing and asks for no password
#
# Updates: system packages (apt, with the NVIDIA driver), snaps (and flatpaks if installed), Claude Code, Codex,
# the Hugging Face CLI, Oh My Pi, uv and its tools, conda (base only), Rust and the tools installed with cargo
# (never wasm-bindgen-cli: its version must match the games that use it).
# Cleans up: packages nothing needs (old kernels too), old snap copies, the system journal beyond 500 MB, old
# Claude Code and Codex versions, caches (uv, pip files older than 60 days, npm, conda, thumbnails), old Hugging
# Face model revisions, Docker leftovers, Trash older than 30 days.
# Only reports: firmware updates, a new Ubuntu release, whether the PC needs a restart.
#
# The root steps go through lelelilo-agents-manager-update-system (updater/update-system.sh), which the one-time
# `sudo ./install-updater.sh` sets up. Without it, a run from the page skips them; a run in a terminal asks for
# your password once instead.
#
# Each step is tried on its own: one that fails or times out never stops the others. What it did is kept in
# ~/.local/state/lelelilo-agents-manager/update/ for the page: run.log (everything printed), steps.tsv (one line per step),
# run.tsv (the run as a whole). The last 10 logs stay in runs/.
set -uo pipefail

DRY=0
case "${1:-}" in
  --dry-run) DRY=1 ;;
  "") ;;
  *) echo "usage: $0 [--dry-run]" >&2; exit 2 ;;
esac

REPO="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)"
ROOT_CMD="${LAM_UPDATE_ROOT_CMD:-/usr/local/sbin/lelelilo-agents-manager-update-system}"
STATE="${LAM_UPDATE_STATE:-$HOME/.local/state/lelelilo-agents-manager/update}"
BOOT="${LAM_UPDATE_BOOT:-/boot}"
NVIDIA_PROC="${LAM_UPDATE_NVIDIA_PROC:-/proc/driver/nvidia/version}"     # there while the NVIDIA driver is loaded
REBOOT_FILE="${LAM_UPDATE_REBOOT_FILE:-/run/reboot-required}"
if [[ -n "${LAM_UPDATE_SCRATCH:-}" ]]; then SCRATCH_BASE="$LAM_UPDATE_SCRATCH"
elif [[ -d /data/scratch && -w /data/scratch ]]; then SCRATCH_BASE=/data/scratch/lelelilo-agents-manager-update      # /tmp is a small RAM disk
else SCRATCH_BASE="$HOME/.cache/lelelilo-agents-manager-update"; fi
SCRATCH="$SCRATCH_BASE/run"     # builds, downloads and temporary files of this run; deleted at the end
(( DRY )) && SCRATCH="$SCRATCH_BASE/dry-$$"
INTERACTIVE=0
[[ -t 0 && -t 1 ]] && INTERACTIVE=1
LOG="$STATE/run.log"
MIN_FREE=$((2 << 30))           # below this on the main disk, clean up first; still below it, skip the updates
KEEP_LOGS=10
CODEX_KEEP=2                    # Codex releases kept per package: the current one and the newest older one
CLAUDE_KEEP=2                   # the same for Claude Code versions
SETUP_CMD="sudo $REPO/install-updater.sh"

export PATH="$HOME/.local/bin:$HOME/.cargo/bin:$PATH:/usr/local/sbin:/usr/sbin:/sbin:/snap/bin"
export NO_COLOR=1 TERM=dumb PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONWARNINGS=ignore
# Where the caches live, if your shell moves them (only plain `export X="/folder"` lines are taken from
# ~/.bashrc; the file is never run).
for var in HF_HOME PIP_CACHE_DIR UV_CACHE_DIR; do
  [[ -n "${!var:-}" ]] && continue
  line=$(grep -E "^export $var=\"/[^\"\$\`]*\"\$" "$HOME/.bashrc" 2>/dev/null | tail -n 1)
  value=${line#*=\"}; value=${value%\"}
  [[ -n "$line" && -d "$value" && -O "$value" && ! -L "$value" ]] && export "$var=$value"
done
CONDA="$HOME/miniconda3/bin/conda"
[[ -x "$CONDA" ]] || CONDA=$(command -v conda 2>/dev/null || true)

have() { command -v "$1" > /dev/null 2>&1; }
log() { printf '%s\n' "$*"; }

# ------------------------------------------------------------------------------------------------ the steps

declare -A NAME=(
  [check]="Checks" [system]="System packages" [snaps]="Snaps" [claude]="Claude Code" [codex]="Codex"
  [hf]="Hugging Face CLI" [omp]="Oh My Pi" [uv]="uv" [conda]="Conda" [rust]="Rust" [cargo]="Cargo tools"
  [clean-system]="Unused packages" [old-versions]="Old app versions" [caches]="Caches" [hf-cache]="Hugging Face cache"
  [docker]="Docker" [trash]="Trash" [firmware]="Firmware" [release]="Ubuntu release" [restart]="Restart"
)
UPDATES=(system snaps claude codex hf omp uv conda rust cargo)
CLEANUPS=(clean-system old-versions caches hf-cache docker trash)
REPORTS=(firmware release restart)
declare -A ST SECS NOTE
STEPS=()                        # the steps of this run, in the order they run
CUR=""                          # the step running now
NET=1
SUDO_MODE=none                  # rule: the one-time setup is done; ask: in a terminal, you typed your password
FREED=0
RESTART=0
RESTART_WHY=""
RUN_ID=$(date +%Y%m%d-%H%M%S)
STARTED=$(date +%s)
RESULT=running
PID_START=0
LOW_DISK=0
R_STATE=ok                      # the verdict of the step running now (see verdict)
R_NOTE=""
OUT=/dev/null                   # a copy of the last command's output, to read its result back
GONE=removed
(( DRY )) && GONE="would be removed"

applies() {                     # is this step for this PC?
  case "$1" in
    claude|codex|hf|omp|uv|docker) have "$1" ;;
    conda) [[ -n "$CONDA" ]] ;;
    rust) have rustup ;;
    cargo) have cargo ;;
    snaps) have snap || have flatpak ;;
    hf-cache) have hf ;;
    firmware) have fwupdmgr ;;
    release) have do-release-upgrade ;;
    *) return 0 ;;
  esac
}

clean_note() { local n="${*//$'\t'/ }"; n="${n//$'\n'/ }"; printf '%s' "${n:0:300}"; }

write_steps() {
  (( DRY )) && return 0
  local id
  {
    printf 'lam-update-steps\t1\n'
    for id in "${STEPS[@]}"; do
      printf '%s\t%s\t%s\t%s\t%s\n' "$id" "${NAME[$id]}" "${ST[$id]}" "${SECS[$id]:-0}" "$(clean_note "${NOTE[$id]:-}")"
    done
  } > "$STATE/steps.tsv.new" && mv -f -- "$STATE/steps.tsv.new" "$STATE/steps.tsv"
}

write_run() {
  (( DRY )) && return 0
  local ended=0
  [[ "$RESULT" != running ]] && ended=$(date +%s)
  {
    printf 'lam-update-run\t1\n'
    printf 'id\t%s\npid\t%s\npid_start\t%s\nstarted\t%s\nended\t%s\nresult\t%s\n' \
      "$RUN_ID" "$$" "$PID_START" "$STARTED" "$ended" "$RESULT"
    printf 'freed\t%s\nfree_root\t%s\nrestart\t%s\nrestart_why\t%s\n' \
      "$FREED" "$(df -B1 --output=avail / 2>/dev/null | tail -n 1 | tr -d ' ')" "$RESTART" "$(clean_note "$RESTART_WHY")"
  } > "$STATE/run.tsv.new" && mv -f -- "$STATE/run.tsv.new" "$STATE/run.tsv"
}

# A step's verdict: ok, warn (done, but look at the note), fail, skip (nothing to do or not possible now),
# note (nothing went wrong, but there is something for you to know).
verdict() { R_STATE=$1; shift; R_NOTE="$*"; }
worse() {                       # keep the worse of the verdict so far and $1, and add $2 to the note
  local rank="skip ok note warn fail" a b
  a=${rank%%"$R_STATE"*}; b=${rank%%"$1"*}
  (( ${#b} > ${#a} )) && R_STATE=$1
  [[ -n "${2:-}" ]] && R_NOTE+="${R_NOTE:+; }$2"
  return 0
}

run_step() {
  local id=$1 t0=$SECONDS before after freed
  CUR=$id
  ST[$id]=running
  write_steps
  printf '\n== %s  [%d/%d] %s\n' "$(date +%H:%M:%S)" "$(step_number "$id")" "${#STEPS[@]}" "${NAME[$id]}"
  R_STATE=ok; R_NOTE=""
  before=$(avail_sum)
  "step_${id//-/_}"
  after=$(avail_sum)
  freed=$(( after - before ))
  # (less than 50 MB is other programs writing and deleting meanwhile, not this step)
  if [[ " ${CLEANUPS[*]} " == *" $id "* ]] && (( freed > 50 << 20 )) && (( ! DRY )); then
    FREED=$(( FREED + freed ))
    R_NOTE+="${R_NOTE:+; }$(human "$freed") freed"
  fi
  ST[$id]=$R_STATE; SECS[$id]=$(( SECONDS - t0 )); NOTE[$id]=$R_NOTE
  printf -- '-- %s (%ss)%s\n' "$R_STATE" "${SECS[$id]}" "${R_NOTE:+: $R_NOTE}"
  CUR=""
  write_steps
}
step_number() { local i; for i in "${!STEPS[@]}"; do [[ "${STEPS[$i]}" == "$1" ]] && { echo $((i + 1)); return; }; done; echo 0; }

# Free space on the disks this run touches (each counted once).
avail_sum() { df -B1 --output=source,avail / "$HOME" /data 2>/dev/null | awk 'NR > 1 && !seen[$1]++ {s += $2} END {print s + 0}'; }
human() { awk -v b="$1" 'BEGIN { split("B KB MB GB TB", u, " "); i = 1; while (b >= 1024 && i < 5) { b /= 1024; i++ }
                                 printf (i == 1 ? "%d %s" : "%.1f %s"), b, u[i] }'; }

# Run a command with a time limit, with nothing to read and without the run's lock. Its output goes to the log
# and to $OUT.
# In a terminal the command stays in the terminal's foreground, so Ctrl-C reaches it; as a unit (from the page),
# systemd stops every process of the run anyway.
run_t() {
  local limit=$1 fg=(); shift
  (( INTERACTIVE )) && fg=(--foreground)
  timeout "${fg[@]}" --kill-after=30 "$limit" "$@" < /dev/null 9>&- 2>&1 | tee "$OUT" 9>&-
  return "${PIPESTATUS[0]}"
}
ver() { "$@" < /dev/null 9>&- 2>/dev/null | grep -oE '[0-9]+(\.[0-9]+)+[A-Za-z0-9.+-]*' | head -n 1; }
changed() {                     # NOTE for a tool update: what it went from and to
  if [[ -z "$2" ]]; then verdict warn "updated, but its version could not be read"
  elif [[ "$1" == "$2" ]]; then verdict ok "up to date ($2)"
  else verdict ok "$1 → $2"; fi
}
need_net() { (( NET )) && return 0; verdict skip "no internet connection"; return 1; }

# A root step. Its program prints "note: ..." lines and exits 0 (ok), 10 (warning) or anything else (failed).
# No time limit here: the root program keeps its own, and an install must never be cut off half-way.
root() {
  local rc notes cmd
  case "$SUDO_MODE" in
    rule) cmd=(sudo -n "$ROOT_CMD" "$1") ;;
    ask) cmd=(sudo "$REPO/updater/update-system.sh" "$1") ;;
    *)
      [[ "$R_NOTE" == *"setup needed"* ]] || worse ok "setup needed: $SETUP_CMD"
      [[ "$R_STATE" == ok ]] && R_STATE=skip
      return 99 ;;
  esac
  "${cmd[@]}" < /dev/null 9>&- 2>&1 | tee "$OUT" 9>&-
  rc=${PIPESTATUS[0]}
  notes=$(sed -n 's/^note: //p' "$OUT" | paste -sd';' - | sed 's/;/; /g')
  case $rc in
    0) worse ok "$notes" ;;
    10) worse warn "$notes" ;;
    124|137) worse fail "${notes:-$1 took too long and was stopped}" ;;
    *) worse fail "${notes:-$1 failed}" ;;
  esac
  return $rc
}

# ------------------------------------------------------------------------------------------------ deleting
# Everything this script deletes goes through remove_path, and only inside these folders (taken as they really
# are on disk, so a link cannot lead it elsewhere). It never crosses into another drive.
ALLOWED=()
allow() { local d; d=$(cd -P -- "$1" 2>/dev/null && pwd) && [[ -O "$d" ]] && ALLOWED+=("$d/"); return 0; }
remove_path() {
  local p dir="" real="" full root ok=()
  for p in "$@"; do
    if [[ "$p" != /* || "$p" == *"/../"* || "$p" == *"/./"* || "$p" == */.. || "$p" == */. ]]; then
      log "not removing $p (not a plain full path)"; continue
    fi
    if [[ "${p%/*}" != "$dir" ]]; then dir=${p%/*}; real=$(cd -P -- "$dir" 2>/dev/null && pwd) || real=""; fi
    [[ -n "$real" ]] || continue
    full="$real/${p##*/}"
    for root in "${ALLOWED[@]}"; do
      [[ "$full" == "$root"?* ]] && { ok+=("$full"); continue 2; }
    done
    log "not removing $p (outside the folders the update cleans)"
  done
  (( ${#ok[@]} )) || return 0
  if (( DRY )); then printf 'would remove %s\n' "${ok[@]}" | head -n 20; return 0; fi
  local i
  for (( i = 0; i < ${#ok[@]}; i += 500 )); do
    rm -rf --one-file-system -- "${ok[@]:i:500}" 9>&- || return 1
  done
}

# Does a running program use $1 or something inside it (as its program, its folder or a loaded file)?
# load_links first: the programs and folders of every running process, read once.
LINKS=()
load_links() { mapfile -t LINKS < <(find /proc/[0-9]*/exe /proc/[0-9]*/cwd -maxdepth 0 -printf '%l\n' 2>/dev/null); }
in_use() {
  local path=$1 link
  for link in "${LINKS[@]}"; do
    [[ "$link" == "$path" || "$link" == "$path"/* || "$link" == "$path (deleted)" ]] && return 0
  done
  grep -qsF -- "$path" /proc/[0-9]*/maps
}

# ------------------------------------------------------------------------------------------------ checks

step_check() {
  if curl -fsS -m 15 -o /dev/null http://connectivity-check.ubuntu.com/ 2>/dev/null ||
     curl -fsS -m 15 -o /dev/null https://github.com/ 2>/dev/null; then
    NET=1
  else
    NET=0; worse warn "no internet connection: only the clean-ups run"
  fi
  local free_root
  free_root=$(df -B1 --output=avail / 2>/dev/null | tail -n 1 | tr -d ' ')
  log "free on the main disk: $(human "${free_root:-0}")"
  log "caches: HF_HOME=${HF_HOME:-(default)} PIP_CACHE_DIR=${PIP_CACHE_DIR:-(default)} UV_CACHE_DIR=${UV_CACHE_DIR:-(default)}"
  (( ${free_root:-0} < MIN_FREE )) && LOW_DISK=1

  if (( DRY )); then
    SUDO_MODE=dry; log "dry run: nothing is changed and no password is asked for"
  elif [[ -x "$ROOT_CMD" ]] && sudo -n "$ROOT_CMD" check > /dev/null 2>&1; then
    SUDO_MODE=rule
    if ! cmp -s -- "$ROOT_CMD" "$REPO/updater/update-system.sh"; then
      worse warn "the root part of the update changed; run once more: $SETUP_CMD"
    fi
  elif (( INTERACTIVE )); then
    log "The one-time setup ($SETUP_CMD) is not done, so sudo asks for your password once:"
    if sudo -v; then
      SUDO_MODE=ask
      ( while sleep 60; do sudo -n -v 2>/dev/null || exit; done ) 9>&- &
      SUDO_KEEP=$!
    else
      worse warn "no password given: the system steps are skipped"
    fi
  else
    worse warn "setup needed for the system steps: $SETUP_CMD"
  fi
  return 0
}

# ------------------------------------------------------------------------------------------------ updates

step_system() {
  need_net || return
  if (( DRY )); then
    local n
    n=$(apt-get -s -q full-upgrade 2>/dev/null | grep -c '^Inst ')
    verdict ok "$n packages would be updated (from the package lists as they are now)"
    return
  fi
  root repair || { [[ $? == 99 ]] && return; }
  driver_note
  root apt-update
  root apt-upgrade
  driver_note
}

# DKMS builds some drivers (NVIDIA's, for one) for each new kernel. One that does not build leaves that kernel's
# install unfinished, and every apt command fails after it until that is fixed: say which driver and kernel.
driver_note() {
  local line kernel mods why
  line=$(grep -m 1 -oE 'Autoinstall on [^ ]+ failed for module\(s\) .*' "$OUT" 2>/dev/null) || return 0
  read -r _ _ kernel _ _ _ mods <<< "$line"
  mods=$(sed -E 's/\([0-9]+\)//g; s/\.$//' <<< "$mods")
  [[ "$R_NOTE" == *"for kernel $kernel"* ]] && return 0
  why=$(grep -m 1 -oE 'Consult /[^ ]+/make\.log' "$OUT" 2>/dev/null)
  worse fail "the $mods driver could not be built for kernel $kernel, so that kernel's install is unfinished${why:+ (why: ${why#Consult })}"
}

# Packages whose install or removal did not finish (dpkg's states U, F, H, W, t, and wanted but only settings left).
unfinished_pkgs() {
  dpkg-query -W -f='${db:Status-Abbrev} ${Package}\n' 2>/dev/null | awk '$1 ~ /^.[UFHWt]/ || $1 == "ic" {print $2}'
}

step_snaps() {
  need_net || return
  if have snap; then
    if (( DRY )); then
      local n
      n=$(snap refresh --list 2>/dev/null | awk 'NR > 1' | wc -l)
      worse ok "$n snaps would be updated"
    else
      root snap-refresh
    fi
  fi
  if have flatpak; then
    if (( DRY )); then worse ok "flatpaks would be updated"; else
      root flatpak
      run_t 1800 flatpak update --user -y --noninteractive > /dev/null || worse warn "your own flatpaks could not be updated"
      run_t 600 flatpak uninstall --user --unused -y --noninteractive > /dev/null || true
    fi
  fi
}

tool_update() {                 # LIMIT VERSION-COMMAND... -- UPDATE-COMMAND...
  local limit=$1; shift
  local vcmd=() before after
  while [[ $# -gt 0 && "$1" != "--" ]]; do vcmd+=("$1"); shift; done
  shift
  need_net || return 1
  before=$(ver "${vcmd[@]}")
  if (( DRY )); then verdict ok "installed: ${before:-?}; would run: $*"; return 0; fi
  if ! run_t "$limit" "$@"; then
    verdict fail "$* failed${before:+ (still $before)}"
    return 1
  fi
  after=$(ver "${vcmd[@]}")
  changed "$before" "$after"
}

step_claude() { tool_update 900 claude --version -- claude update; }
step_codex() { tool_update 900 codex --version -- codex update; }
step_hf() { tool_update 900 hf version -- hf update; }
step_omp() { tool_update 900 omp --version -- omp update; }

step_uv() {
  need_net || return
  local before after
  before=$(ver uv --version)
  if (( DRY )); then verdict ok "installed: $before; would update uv and its tools"; return; fi
  if ! run_t 600 uv self update; then
    grep -qi 'external package manager\|self-update is not' "$OUT" || worse warn "uv could not update itself"
  fi
  after=$(ver uv --version)
  run_t 1800 uv tool upgrade --all || worse warn "some uv tools could not be updated"
  if [[ "$R_STATE" == ok ]]; then changed "$before" "$after"; R_NOTE+="; tools upgraded"; fi
}

step_conda() {
  need_net || return
  local before after
  before=$(ver "$CONDA" --version)
  if (( DRY )); then verdict ok "installed: $before; would update conda in base"; return; fi
  if ! run_t 1800 "$CONDA" update -n base -y conda; then
    if grep -qi 'terms of service' "$OUT"; then
      verdict warn "the channel's terms need accepting once, in a terminal: conda tos accept"
    else
      verdict fail "conda update failed"
    fi
    return
  fi
  after=$(ver "$CONDA" --version)
  changed "$before" "$after"
}

rust_busy() { pgrep -u "$UID" -x 'cargo|rustc|rustup' > /dev/null 2>&1; }

step_rust() {
  need_net || return
  if rust_busy; then verdict skip "a Rust build is running; it updates next time"; return; fi
  tool_update 3600 rustc --version -- rustup update
}

# How each tool was installed (`cargo install --features cli ...` and the like), so a rebuild gets the same options:
# one line per tool that had any, its name and the options, from cargo's own record of what it installed.
cargo_options() {
  local record="${CARGO_HOME:-$HOME/.cargo}/.crates2.json"
  [[ -r "$record" ]] || return 0
  /usr/bin/python3 -I -c '
import json, re, sys
word = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_/+.-]*$")
for key, how in json.load(open(sys.argv[1])).get("installs", {}).items():
    opts = []
    if how.get("all_features"):
        opts.append("--all-features")
    if how.get("no_default_features"):
        opts.append("--no-default-features")
    features = [f for f in how.get("features") or [] if word.match(f)]
    if features:
        opts += ["--features", ",".join(features)]
    if opts:
        print(key.split(" ")[0], *opts)
' "$record" < /dev/null 2>/dev/null
}
cargo_has() { cargo install --list 2>/dev/null | sed -n "s/^$1 v\([0-9][^ :]*\):\$/\1/p" | head -n 1; }

step_cargo() {
  need_net || return
  if rust_busy; then verdict skip "a Rust build is running; it updates next time"; return; fi
  local name have_v latest rebuilt=() failed=() kept="" extra=() line
  local -A opts=()
  while read -r name line; do opts[$name]=$line; done < <(cargo_options)
  while read -r name have_v; do
    if [[ "$name" == wasm-bindgen-cli ]]; then kept=" (wasm-bindgen-cli left at $have_v: it must match the games)"; continue; fi
    latest=$(timeout 60 cargo search --limit 1 -q "$name" < /dev/null 9>&- 2>/dev/null |
             sed -n "s/^$name = \"\([0-9][^\"]*\)\".*/\1/p" | head -n 1)
    [[ -n "$latest" && "$latest" != "$have_v" ]] || continue
    [[ "$(printf '%s\n%s\n' "$have_v" "$latest" | sort -V | tail -n 1)" == "$latest" ]] || continue
    if (( DRY )); then rebuilt+=("$name $have_v → $latest"); continue; fi
    read -ra extra <<< "${opts[$name]:-}"
    # (cargo can succeed and install nothing, as when the program needs a feature that was not asked for)
    if CARGO_TARGET_DIR="$SCRATCH/target" run_t 3600 cargo install --locked "${extra[@]}" "$name" &&
       [[ "$(cargo_has "$name")" == "$latest" ]]; then
      rebuilt+=("$name $have_v → $latest")
    else
      failed+=("$name")
    fi
  done < <(cargo install --list 2>/dev/null | sed -n 's/^\([A-Za-z0-9_-]*\) v\([0-9][^ :]*\):$/\1 \2/p')
  local done_word="rebuilt"; (( DRY )) && done_word="would rebuild"
  if (( ${#failed[@]} )); then verdict warn "could not rebuild: ${failed[*]}"; fi
  if (( ${#rebuilt[@]} )); then worse ok "$done_word: $(printf '%s, ' "${rebuilt[@]}" | sed 's/, $//')"
  elif (( ! ${#failed[@]} )); then worse ok "all up to date"; fi
  R_NOTE+="$kept"
}

# ------------------------------------------------------------------------------------------------ clean-up

step_clean_system() {
  if (( DRY )); then
    local n d
    n=$(apt-get -s -q autoremove --purge 2>/dev/null | grep -c '^Purg ')
    d=$(snap list --all 2>/dev/null | awk 'NR > 1 && $NF ~ /disabled/' | wc -l)
    verdict ok "$n unused packages and $d old snap copies would be removed"
    return
  fi
  # Old kernels go only once the system packages are in order: removing one while the newest kernel's install is
  # unfinished can leave the PC with no kernel that starts, and the removal itself fails half-way.
  local stuck
  stuck=$(unfinished_pkgs | head -n 3 | paste -sd' ' -)
  if [[ "${ST[system]:-}" == fail || -n "$stuck" ]]; then
    worse note "old kernels and unused packages left alone until the system packages install cleanly${stuck:+ (unfinished: $stuck)}"
  else
    root apt-clean || { [[ $? == 99 ]] && return; }
  fi
  have snap && root snap-clean
  root journal
}

# Old versions of an app kept as whole folders or files in DIR, with CURRENT the one in use. Keeps the current
# one and the newest older ones up to KEEP, and any a running program still uses. Lists what can go in REMOVE.
pick_old() {                    # DIR CURRENT KEEP NAME-PATTERN TYPE(d|f)
  local dir=$1 current=$2 keep=$3 pattern=$4 type=$5 name kept=1
  REMOVE=()
  while IFS= read -r name; do
    [[ "$dir/$name" == "$current" ]] && continue
    if (( kept < keep )); then kept=$((kept + 1)); continue; fi
    REMOVE+=("$dir/$name")
  done < <(find "$dir" -mindepth 1 -maxdepth 1 -type "$type" -regextype posix-extended -regex ".*/$pattern" -printf '%f\n' | sort -rV)
}

prune_claude() {
  local dir="$HOME/.local/share/claude/versions" current path name pid count=0
  [[ -d "$dir" && ! -L "$dir" ]] || return 0
  dir=$(cd -P -- "$dir" && pwd)
  current=$(readlink -f "$HOME/.local/bin/claude" 2>/dev/null)
  if [[ "${current%/*}" != "$dir" || ! -f "$current" ]]; then
    log "Claude Code: the claude command does not point into its versions folder, so they are left alone"; return 0
  fi
  pick_old "$dir" "$current" "$CLAUDE_KEEP" '[0-9]+\.[0-9]+\.[0-9]+' f
  for path in "${REMOVE[@]}"; do
    name=${path##*/}
    pid=$(grep -oE '"pid": *[0-9]+' "$HOME/.local/state/claude/locks/$name.lock" 2>/dev/null | grep -oE '[0-9]+$')
    if [[ -n "$pid" && -d "/proc/$pid" ]] || in_use "$path"; then log "Claude Code $name: still in use, kept"; continue; fi
    remove_path "$path" > /dev/null && count=$((count + 1)) && log "Claude Code $name: $GONE"
  done
  (( count )) && worse ok "$count old Claude Code versions $GONE"
  return 0
}

prune_codex() {
  local kind pkg rel current path name count=0
  for kind in standalone app-server-daemon; do
    pkg="$HOME/.codex/packages/$kind"; rel="$pkg/releases"
    [[ -d "$rel" && ! -L "$rel" ]] || continue
    rel=$(cd -P -- "$rel" && pwd)
    current=$(readlink -f "$pkg/current" 2>/dev/null)
    if [[ -z "$current" || ! -d "$current" || "${current%/*}" != "$rel" ]]; then
      log "Codex $kind: 'current' does not point into releases/, so they are left alone"; continue
    fi
    pick_old "$rel" "$current" "$CODEX_KEEP" '[0-9]+\.[0-9]+\.[0-9]+[A-Za-z0-9._-]*' d
    (( ${#REMOVE[@]} )) || continue
    exec 8>> "$pkg/install.lock" || continue
    if ! flock -n 8; then exec 8>&-; log "Codex $kind: it is installing right now, skipped"; continue; fi
    for path in "${REMOVE[@]}"; do
      name=${path##*/}
      if in_use "$path"; then log "Codex $kind $name: still in use, kept"; continue; fi
      remove_path "$path" 8>&- > /dev/null && count=$((count + 1)) && log "Codex $kind $name: $GONE"
    done
    exec 8>&-
  done
  (( count )) && worse ok "$count old Codex releases $GONE"
  return 0
}

step_old_versions() {
  load_links
  allow "$HOME/.local/share/claude/versions"
  allow "$HOME/.codex/packages/standalone/releases"
  allow "$HOME/.codex/packages/app-server-daemon/releases"
  prune_claude
  if [[ "${ST[codex]:-}" == fail ]]; then
    worse ok "Codex releases left alone because its update failed"
  else
    prune_codex
  fi
  [[ -z "$R_NOTE" ]] && R_NOTE="nothing old to remove"
  return 0
}

step_caches() {
  local done_=() rc
  if have uv; then
    if (( DRY )); then done_+=("uv")
    else
      run_t 300 uv cache prune > /dev/null; rc=$?
      if (( rc == 124 || rc == 137 )); then worse warn "uv cache busy (a uv command was running)"
      elif (( rc != 0 )); then worse warn "uv cache could not be pruned"
      else done_+=("uv"); fi
    fi
  fi
  local pip="${PIP_CACHE_DIR:-$HOME/.cache/pip}"
  if [[ -d "$pip" && ! -L "$pip" && -O "$pip" ]]; then
    allow "$pip"
    local old=()
    mapfile -d '' old < <(find "$pip" -xdev -type f -mtime +60 -print0 2>/dev/null)
    if (( ${#old[@]} )); then
      if remove_path "${old[@]}" > /dev/null; then done_+=("pip (${#old[@]} files older than 60 days)")
      else worse warn "some old pip files could not be removed"; fi
    fi
  fi
  if have npm; then
    if (( DRY )); then done_+=("npm")
    elif run_t 900 npm cache verify > /dev/null; then done_+=("npm")
    else worse warn "npm cache could not be checked"; fi
  fi
  if [[ -n "$CONDA" ]]; then
    if (( DRY )); then done_+=("conda")
    elif run_t 900 "$CONDA" clean --all -y > /dev/null; then done_+=("conda")
    else worse warn "conda caches could not be cleaned"; fi
  fi
  local thumbs="$HOME/.cache/thumbnails"
  if [[ -d "$thumbs" && ! -L "$thumbs" ]]; then
    allow "$thumbs"
    local t=()
    mapfile -d '' t < <(find "$thumbs" -mindepth 1 -maxdepth 1 -print0)
    (( ${#t[@]} )) && remove_path "${t[@]}" > /dev/null && done_+=("thumbnails")
  fi
  if (( ${#done_[@]} )); then
    worse ok "$( (( DRY )) && echo 'would clean' || echo 'cleaned'): $(printf '%s, ' "${done_[@]}" | sed 's/, $//')"
  else
    worse ok "nothing to clean"
  fi
  return 0
}

# Old revisions of downloaded models: a revision no branch or tag points to any more, of a model that still has
# one that is current. A model whose only copy is pinned to a commit is kept whole, and so are unfinished downloads.
step_hf_cache() {
  local hub="${HF_HOME:-$HOME/.cache/huggingface}/hub"
  [[ -d "$hub" ]] || { verdict skip "no Hugging Face cache"; return; }
  if find /proc/[0-9]*/fd -maxdepth 1 -lname "$hub/*" -print -quit 2>/dev/null | grep -q .; then
    verdict skip "a program is using downloaded models right now; it is cleaned next time"; return
  fi
  local old=()
  mapfile -t old < <(timeout 300 hf cache ls --revisions --json < /dev/null 9>&- 2>/dev/null | /usr/bin/python3 -I -c '
import json, sys
revs = json.load(sys.stdin)
current = {(r["repo_type"], r["repo_id"]) for r in revs if r.get("refs")}
for r in revs:
    rev = r.get("revision", "")
    if not r.get("refs") and (r["repo_type"], r["repo_id"]) in current and len(rev) == 40 and all(c in "0123456789abcdef" for c in rev):
        print(rev)
' 2>/dev/null)
  if (( ! ${#old[@]} )); then verdict ok "no old model revisions"; return; fi
  if (( DRY )); then run_t 300 hf cache rm --dry-run "${old[@]}"; verdict ok "${#old[@]} old model revisions would be removed"; return; fi
  run_t 900 hf cache rm -y "${old[@]}" > /dev/null || { verdict warn "hf cache rm failed"; return; }
  verdict ok "${#old[@]} old model revisions removed"
}

step_docker() {
  if ! docker info > /dev/null 2>&1; then verdict skip "Docker is not running or not open to you"; return; fi
  if (( DRY )); then verdict ok "would remove dangling images and build cache older than 30 days"; return; fi
  run_t 900 docker image prune -f > /dev/null || worse warn "docker image prune failed"
  run_t 900 docker builder prune -f --filter until=720h > /dev/null || worse warn "docker builder prune failed"
}

# Trash: items deleted more than 30 days ago (each has an .trashinfo file written when it was deleted).
step_trash() {
  local bin info name count=0 bins=("$HOME/.local/share/Trash")
  local m
  for m in ${LAM_UPDATE_TRASH_MOUNTS-/data}; do [[ -d "$m/.Trash-$UID" ]] && bins+=("$m/.Trash-$UID"); done
  for bin in "${bins[@]}"; do
    [[ -d "$bin/info" && ! -L "$bin" && -O "$bin" ]] || continue
    allow "$bin/files"; allow "$bin/info"
    while IFS= read -r -d '' info; do
      name=${info##*/}; name=${name%.trashinfo}
      [[ -n "$name" ]] || continue
      remove_path "$bin/files/$name" "$info" > /dev/null && count=$((count + 1))
    done < <(find "$bin/info" -mindepth 1 -maxdepth 1 -type f -name '*.trashinfo' -mtime +30 -print0 2>/dev/null)
  done
  if (( DRY )); then verdict ok "$count items would be removed"
  elif (( count )); then verdict ok "$count items removed"
  else verdict ok "nothing older than 30 days"; fi
}

# ------------------------------------------------------------------------------------------------ reports

step_firmware() {
  run_t 180 fwupdmgr get-updates --no-unreported-check --no-metadata-check > /dev/null
  case $? in
    0) verdict note "firmware updates are available: install them from the Firmware Updater app" ;;
    2) verdict ok "no firmware updates" ;;
    *) verdict skip "fwupd did not say" ;;
  esac
}

step_release() {
  need_net || return
  if run_t 180 do-release-upgrade -c > /dev/null; then
    local which
    which=$(grep -oE "New release '[^']+'" "$OUT" | head -n 1)
    verdict note "${which:-a new Ubuntu release} is available; upgrade by hand when it suits you"
  else
    verdict ok "this is the newest release for you"
  fi
}

# True if process $1 runs a program or library that has since been replaced on disk.
runs_outdated_code() {
  local pid=$1
  [[ "$pid" =~ ^[1-9][0-9]*$ ]] || return 1
  [[ "$(readlink "/proc/$pid/exe" 2>/dev/null)" == *" (deleted)" ]] && return 0
  awk '$6 ~ /^\/usr\// && $7 == "(deleted)" { found = 1 } END { exit !found }' "/proc/$pid/maps" 2>/dev/null
}

# The newest kernel in /boot is the one a restart normally starts. Prints what it lacks, if anything: its boot image
# (made last when a kernel installs) and, while the NVIDIA driver is in use, that driver.
kernel_not_ready() {
  local newest missing=()
  newest=$(find "$BOOT" -maxdepth 1 -type f -name 'vmlinuz-*' -printf '%f\n' 2>/dev/null | sed 's/^vmlinuz-//' | sort -V | tail -n 1)
  [[ -n "$newest" && "$newest" != "$(uname -r)" ]] || return 0
  [[ -e "$BOOT/initrd.img-$newest" ]] || missing+=("boot image")
  if [[ -e "$NVIDIA_PROC" ]] && ! modinfo -k "$newest" -F version nvidia > /dev/null 2>&1; then
    missing+=("NVIDIA driver")
  fi
  (( ${#missing[@]} )) || return 0
  printf 'the newest kernel, %s, is not ready (missing: %s)' "$newest" "$(printf '%s, ' "${missing[@]}" | sed 's/, $//')"
}

step_restart() {
  local why=() loaded installed pkgs svc pid
  if [[ -e "$REBOOT_FILE" ]]; then
    pkgs=$(sort -u "$REBOOT_FILE.pkgs" 2>/dev/null | head -n 4 | paste -sd' ' -)
    why+=("updates${pkgs:+ ($pkgs)}")
  fi
  if [[ -r "$NVIDIA_PROC" ]]; then
    loaded=$(grep -oE ' [0-9]+\.[0-9]+(\.[0-9]+)? ' "$NVIDIA_PROC" | head -n 1 | tr -d ' ')
    installed=$(modinfo -F version nvidia 2>/dev/null)
    [[ -n "$loaded" && -n "$installed" && "$loaded" != "$installed" ]] && why+=("graphics driver $loaded → $installed")
  fi
  local unready
  unready=$(kernel_not_ready)
  if [[ -n "$unready" ]]; then
    # Restarting would be into that kernel, so no restart is asked for until it is fixed.
    verdict warn "$unready; keep starting the PC on $(uname -r) until it is fixed"
    (( ${#why[@]} )) && R_NOTE+="; then restart for: $(printf '%s, ' "${why[@]}" | sed 's/, $//')"
  elif (( ${#why[@]} )); then
    RESTART=1; RESTART_WHY=$(printf '%s, ' "${why[@]}" | sed 's/, $//')
    verdict note "when you can, for: $RESTART_WHY"
  else
    verdict ok "no restart needed"
  fi
  # The Agents Manager itself, if an update replaced the Python it runs on. Nothing else is restarted.
  for svc in lelelilo-agents-manager lelelilo-agents-manager-terminal; do
    pid=$(systemctl --user show -p MainPID --value "$svc" 2>/dev/null)
    runs_outdated_code "$pid" || continue
    if (( DRY )); then log "$svc uses replaced files: would restart it"; continue; fi
    systemctl --user restart "$svc" 9>&- && log "$svc used replaced files: restarted it"
  done
  return 0
}

# ------------------------------------------------------------------------------------------------ the run

finish() {
  [[ -n "${SUDO_KEEP:-}" ]] && kill "$SUDO_KEEP" 2>/dev/null
  if [[ -n "$CUR" ]]; then ST[$CUR]=fail; NOTE[$CUR]="stopped before it finished"; CUR=""; fi
  local id
  for id in "${STEPS[@]}"; do [[ "${ST[$id]}" == pending ]] && ST[$id]=skip; done
  write_steps
  write_run
  [[ -d "$SCRATCH" ]] && DRY=0 remove_path "$SCRATCH" > /dev/null
  return 0
}
on_signal() { trap "" PIPE; trap - TERM INT HUP; RESULT=interrupted; log ""; log "== stopped"; finish; exit 143; }

main() {
  if (( ! DRY )); then
    mkdir -p -- "$STATE/runs" || { echo "cannot write $STATE" >&2; exit 1; }
    exec 9> "$STATE/lock"
    flock -n 9 || { echo "Another update is already running." >&2; exit 75; }
    allow "$STATE/runs"
    # Keep the last run's log, and the newest few before it.
    local last
    last=$(sed -n 's/^id\t\([0-9-]*\)$/\1/p' "$STATE/run.tsv" 2>/dev/null)
    [[ -f "$LOG" && -n "$last" ]] && mv -f -- "$LOG" "$STATE/runs/$last.log"
    local old=()
    mapfile -t old < <(find "$STATE/runs" -maxdepth 1 -type f -name '*.log' -printf '%f\n' | sort -r | tail -n +$((KEEP_LOGS + 1)))
    (( ${#old[@]} )) && remove_path "${old[@]/#/$STATE/runs/}" > /dev/null
    : > "$LOG"
    if (( INTERACTIVE )); then exec > >(tee -a "$LOG" 9>&-) 2>&1; else exec >> "$LOG" 2>&1; fi
  fi
  mkdir -p -- "$SCRATCH/tmp" && export TMPDIR="$SCRATCH/tmp"
  allow "$SCRATCH_BASE"
  OUT="$SCRATCH/out"
  local stat rest
  read -r stat < /proc/$$/stat; rest=${stat##*) }; read -ra fields <<< "$rest"; PID_START=${fields[19]}
  trap on_signal TERM INT HUP PIPE

  local id
  for id in check "${UPDATES[@]}" "${CLEANUPS[@]}" "${REPORTS[@]}"; do
    applies "$id" && { STEPS+=("$id"); ST[$id]=pending; }
  done
  (( DRY )) || { have flatpak && NAME[snaps]="Snaps and Flatpaks"; }
  write_steps
  write_run
  log "Lelelilo Agents Manager, full update, $(date '+%A %-d %B %Y, %H:%M')$( (( DRY )) && echo ' (dry run)')"

  LOW_DISK=0
  run_step check
  if (( LOW_DISK )); then
    log "Less than $(human $MIN_FREE) free on the main disk: cleaning up first."
    STEPS=(check "${CLEANUPS[@]}" "${UPDATES[@]}" "${REPORTS[@]}")
    local keep=() s; for s in "${STEPS[@]}"; do [[ -n "${ST[$s]:-}" ]] && keep+=("$s"); done; STEPS=("${keep[@]}")
    for id in "${CLEANUPS[@]}"; do [[ -n "${ST[$id]:-}" ]] && run_step "$id"; done
    if (( $(df -B1 --output=avail / | tail -n 1) < MIN_FREE )); then
      for id in "${UPDATES[@]}"; do [[ -n "${ST[$id]:-}" ]] && { ST[$id]=skip; NOTE[$id]="not enough free space on the main disk"; }; done
    else
      for id in "${UPDATES[@]}"; do [[ "${ST[$id]:-}" == pending ]] && run_step "$id"; done
    fi
  else
    for id in "${UPDATES[@]}" "${CLEANUPS[@]}"; do [[ -n "${ST[$id]:-}" ]] && run_step "$id"; done
  fi
  for id in "${REPORTS[@]}"; do [[ -n "${ST[$id]:-}" ]] && run_step "$id"; done

  RESULT=ok
  local problems=()
  for id in "${STEPS[@]}"; do
    case "${ST[$id]}" in
      fail) RESULT=fail; problems+=("${NAME[$id]}: ${NOTE[$id]}") ;;
      warn) [[ $RESULT == ok ]] && RESULT=warn; problems+=("${NAME[$id]}: ${NOTE[$id]}") ;;
    esac
  done
  log ""
  local took="$SECONDS s"; (( SECONDS >= 60 )) && took="$(( (SECONDS + 30) / 60 )) min"
  log "== Done in $took. Freed $(human "$FREED").$( (( RESTART )) && echo " Restart needed: $RESTART_WHY." )"
  for id in "${problems[@]}"; do log "   ! $id"; done
  finish
  [[ $RESULT != fail ]]
}

[[ "${BASH_SOURCE[0]}" == "$0" ]] && main "$@"
