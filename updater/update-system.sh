#!/bin/bash
# The part of the full update that needs root. update-pc.sh (which runs as you) calls it once per step:
#
#   lelelilo-agents-manager-update-system VERB
#
#   check          answers "ok": lets update-pc.sh see that the one-time setup is done
#   repair         finishes an install that was interrupted (dpkg --configure -a, apt-get -f install)
#   apt-update     refreshes the package lists (a source that fails is a warning, not a stop)
#   apt-upgrade    installs every update, keeping your existing config files; never removes a package to do it
#   apt-clean      removes packages nothing needs any more (old kernels too), leftover configs, downloaded .debs
#   snap-refresh   updates the snaps; one that is open right now updates when you close it
#   snap-clean     removes the old copies snap keeps of each snap, and keeps at most 2 from now on
#   flatpak        updates the system's flatpaks and removes the runtimes nothing uses (if flatpak is installed)
#   journal        trims the system journal to 500 MB and one month
#
# install-updater.sh copies this file to /usr/local/sbin/lelelilo-agents-manager-update-system (owned by root) and lets your
# account run exactly these verbs with sudo without a password. It takes no other words and reads nothing
# from your home folder; all it writes is its own output. Lines starting with "note: " are the step's result
# for the page. Exit code: 0 ok, 10 done with a warning, anything else failed.

VERBS="check repair apt-update apt-upgrade apt-clean snap-refresh snap-clean flatpak journal"

verb="${1:-}"
if [[ $# -ne 1 || " $VERBS " != *" $verb "* ]]; then
  echo "usage: lelelilo-agents-manager-update-system {${VERBS// /|}}" >&2
  exit 2
fi
if [[ $EUID -ne 0 ]]; then
  echo "lelelilo-agents-manager-update-system must run as root (update-pc.sh calls it with sudo)." >&2
  exit 2
fi
# Start again with nothing from the caller's environment.
if [[ "${LAM_CLEAN:-}" != "1" ]]; then
  exec /usr/bin/env -i LAM_CLEAN=1 PATH=/usr/sbin:/usr/bin:/sbin:/bin HOME=/root LANG=C.UTF-8 \
    DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l /bin/bash "$0" "$verb"
fi
umask 022
cd / || exit 1
set -uo pipefail

WARN=10
APT=(apt-get -y -q
     -o DPkg::Lock::Timeout=900
     -o Dpkg::Options::=--force-confdef
     -o Dpkg::Options::=--force-confold
     -o Dpkg::Progress-Fancy=0
     -o Dpkg::Use-Pty=0
     -o APT::Color=0)
PKG_OK='^[a-z0-9][a-z0-9+.-]*(:[a-z0-9]+)?$'          # a Debian package name (with an optional :arch)
SNAP_OK='^[a-z0-9][a-z0-9-]*$'

note() { printf 'note: %s\n' "$*"; }

# "N upgraded, N newly installed, N to remove and N not upgraded." -> "N upgraded, N new"
apt_counts() {
  local line
  line=$(grep -E '^[0-9]+ upgraded, [0-9]+ newly installed' "$1" | tail -n 1)
  [[ -n "$line" ]] || return 0
  local up new rm held
  read -r up _ new _ _ rm _ _ _ held _ <<< "${line//,/}"
  printf '%s upgraded, %s new' "$up" "$new"
  (( rm > 0 )) && printf ', %s removed' "$rm"
  (( held > 0 )) && printf ', %s held back' "$held"
  return 0
}

OUT=$(mktemp) || exit 1
trap 'rm -f -- "$OUT"' EXIT
# Run a command, show its output and keep a copy in $OUT for reading the result back.
run() { "$@" < /dev/null 2>&1 | tee "$OUT"; return "${PIPESTATUS[0]}"; }

case "$verb" in
  check)
    echo "ok"
    ;;

  repair)
    run dpkg --configure -a || { note "dpkg could not finish an earlier install"; exit 1; }
    if ! apt-get check > /dev/null 2>&1; then
      run "${APT[@]}" -f install || { note "broken packages could not be fixed"; exit 1; }
      note "fixed an interrupted install"
    fi
    ;;

  apt-update)
    for try in 1 2 3; do
      timeout 600 "${APT[@]}" update < /dev/null 2>&1 | tee "$OUT"
      (( PIPESTATUS[0] == 0 )) && exit 0
      (( try < 3 )) && { echo "(trying again in 20 seconds)"; sleep 20; }
    done
    if grep -qE "changed its '(Suite|Label|Origin|Codename)' value" "$OUT"; then
      note "a package source changed its name; check it, then run: sudo apt update --allow-releaseinfo-change"
    else
      hosts=$(grep -oE '^(E|W): .*https?://[^/ ]+' "$OUT" | grep -oE 'https?://[^/ ]+' | sed 's|.*://||' | sort -u | head -n 3 | paste -sd, -)
      note "some package sources did not answer${hosts:+ ($hosts)}; the others were used"
    fi
    exit $WARN
    ;;

  apt-upgrade)
    # full-upgrade may remove packages to make an update fit. If it wants to, do the plain upgrade (which never
    # removes anything) and leave the rest for you to look at.
    removals=$(apt-get -s -q -o Dpkg::Options::=--force-confold full-upgrade 2>/dev/null | grep '^Remv ' | cut -d' ' -f2 | head -n 8 | paste -sd' ' -)
    status=0
    if [[ -n "$removals" ]]; then
      echo "full-upgrade would remove: $removals -- doing a plain upgrade instead"
      run "${APT[@]}" upgrade --with-new-pkgs || { note "apt-get upgrade failed"; exit 1; }
      counts=$(apt_counts "$OUT")
      note "${counts:-done}; some updates need packages removed, so they wait for you: sudo apt full-upgrade (it would remove $removals)"
      status=$WARN
    else
      run "${APT[@]}" full-upgrade || { note "apt-get full-upgrade failed"; exit 1; }
      counts=$(apt_counts "$OUT")
      [[ -n "$counts" ]] && note "$counts"
    fi
    # The NVIDIA driver is built for each kernel. If the newest kernel has none, restarting into it would leave
    # the PC without its graphics driver: say so loudly.
    if [[ -e /proc/driver/nvidia/version ]]; then
      newest=$(ls /boot/vmlinuz-* 2>/dev/null | sed 's|^/boot/vmlinuz-||' | sort -V | tail -n 1)
      if [[ -n "$newest" ]] && ! modinfo -k "$newest" -F version nvidia > /dev/null 2>&1; then
        note "do not restart yet: the NVIDIA driver was not built for the new kernel $newest (try: sudo dkms autoinstall)"
        exit 1
      fi
    fi
    exit $status
    ;;

  apt-clean)
    status=0
    run "${APT[@]}" autoremove --purge || { note "apt-get autoremove failed"; status=1; }
    removed=$(grep -cE '^(Removing|Purging) ' "$OUT")
    # Packages that are gone but left their settings behind ("rc"). The list comes from dpkg, here. Boot loader
    # packages keep theirs: purging grub-pc's deletes /etc/default/grub even while grub-efi uses it (it did here).
    mapfile -t leftover < <(dpkg-query -W -f='${db:Status-Abbrev} ${Package}\n' 2>/dev/null | awk '$1 == "rc" {print $2}' | grep -E "$PKG_OK" | grep -vE '^(grub|shim)')
    if (( ${#leftover[@]} > 0 )); then
      run "${APT[@]}" purge -- "${leftover[@]}" || { note "leftover settings could not be removed"; status=$WARN; }
    fi
    "${APT[@]}" clean < /dev/null 2>&1 || true
    note "$removed unused packages removed, ${#leftover[@]} leftover settings cleared, downloads deleted"
    exit $status
    ;;

  snap-refresh)
    command -v snap > /dev/null || { note "snap is not installed"; exit 0; }
    timeout 300 snap refresh --list < /dev/null 2>&1 | tee "$OUT"
    listed=${PIPESTATUS[0]}
    # When the list fails, its output is an error message: never read snap names out of it ("context" from
    # "context deadline exceeded" was once taken for a snap).
    if (( listed != 0 )); then
      if (( listed == 124 )) || grep -qE 'https://[a-z.]*snapcraft\.io|unable to contact snap store' "$OUT"; then
        note "the snap store did not answer, so snaps were not checked (snap also updates them by itself later)"
        exit $WARN
      fi
      err=$(grep -m 1 '^error: ' "$OUT" | cut -c 8-160)
      note "snap could not list its updates${err:+: $err}"
      exit 1
    fi
    mapfile -t waiting < <(awk 'NR > 1 {print $1}' "$OUT" | grep -E "$SNAP_OK")
    if (( ${#waiting[@]} == 0 )); then
      note "all snaps are up to date"
      exit 0
    fi
    done_=(); open=(); failed=()
    for name in "${waiting[@]}"; do
      timeout 1200 snap refresh -- "$name" < /dev/null 2>&1 | tee "$OUT"
      if (( PIPESTATUS[0] == 0 )); then
        done_+=("$name")
      elif grep -qiE 'running apps|inhibit|close the app' "$OUT"; then
        open+=("$name")
      else
        failed+=("$name")
      fi
    done
    msg="${#done_[@]} updated"
    (( ${#open[@]} > 0 )) && msg+="; ${open[*]} open now, so they update when you close them"
    (( ${#failed[@]} > 0 )) && msg+="; failed: ${failed[*]}"
    note "$msg"
    (( ${#failed[@]} > 0 )) && exit 1
    (( ${#open[@]} > 0 )) && exit $WARN
    exit 0
    ;;

  snap-clean)
    command -v snap > /dev/null || { note "snap is not installed"; exit 0; }
    retain=$(snap get system refresh.retain 2>/dev/null)
    if [[ ! "$retain" =~ ^[0-9]+$ ]] || (( retain > 2 )); then
      snap set system refresh.retain=2 && echo "snap keeps 2 copies of each snap from now on"
    fi
    count=0; status=0
    while read -r name rev; do
      [[ "$name" =~ $SNAP_OK && "$rev" =~ ^[0-9]+$ ]] || continue
      if timeout 300 snap remove "$name" --revision="$rev" < /dev/null 2>&1; then
        count=$((count + 1))
      else
        status=$WARN
      fi
    done < <(LANG=C snap list --all 2>/dev/null | awk 'NR > 1 && $NF ~ /disabled/ {print $1, $3}')
    note "$count old snap copies removed"
    exit $status
    ;;

  flatpak)
    command -v flatpak > /dev/null || { note "flatpak is not installed"; exit 0; }
    status=0
    run flatpak update --system -y --noninteractive || status=1
    run flatpak uninstall --system --unused -y --noninteractive || status=$WARN
    exit $status
    ;;

  journal)
    run journalctl --vacuum-size=500M --vacuum-time=1month || { note "the journal could not be trimmed"; exit $WARN; }
    freed=$(grep -oE 'freed [0-9.]+[KMGT]?B?' "$OUT" | tail -n 1)
    note "journal trimmed${freed:+ ($freed)}"
    ;;
esac
exit 0
