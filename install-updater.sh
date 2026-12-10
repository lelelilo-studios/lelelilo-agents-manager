#!/bin/bash
# One-time setup so the full update (updater/update-pc.sh, the "Update PC" button) can do its root steps
# without anyone typing a password:
#
#   sudo ./install-updater.sh            install, or bring up to date after updater/update-system.sh changed
#   sudo ./install-updater.sh --remove   undo
#
# It copies updater/update-system.sh to /usr/local/sbin/lelelilo-agents-manager-update-system, owned by root so nothing
# running as you can change it, and adds /etc/sudoers.d/lelelilo-agents-manager-update, which lets your account run that
# program with exactly one of its fixed verbs (apt update/upgrade/clean-up, snaps, journal) and nothing else.
# Note what that means: anything running as you (an agent, or a terminal opened from the page) can then run
# those updates and clean-ups as root without a password. It cannot run anything else as root.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET=/usr/local/sbin/lelelilo-agents-manager-update-system
RULE=/etc/sudoers.d/lelelilo-agents-manager-update          # no dot in the name: sudo skips files that have one
# The same two files as this script installed them before the app was renamed (it was "PC Health"). Nothing uses
# them any more, and a root program with a sudo rule that nobody looks after should not stay: both runs remove them.
BEFORE=(/etc/sudoers.d/pc-health-update /usr/local/sbin/pc-health-update-system)
SOURCE="$HERE/updater/update-system.sh"

if [[ $EUID -ne 0 ]]; then
  echo "Run me with sudo:  sudo $0 ${1:-}"
  exit 1
fi
user="${SUDO_USER:-}"
if [[ ! "$user" =~ ^[a-z_][a-z0-9_-]{0,31}$ || "$user" == root ]]; then
  echo "Run me with sudo from your own account (not as root directly)."
  exit 1
fi

case "${1:-}" in
  --remove)
    rm -f -- "$RULE" "$RULE.new" "$TARGET" "${BEFORE[@]}"
    echo "Removed. The Update PC button now asks for this setup again."
    exit 0
    ;;
  "") ;;
  *) echo "usage: sudo $0 [--remove]"; exit 2 ;;
esac

[[ -f "$SOURCE" ]] || { echo "Missing $SOURCE"; exit 1; }
install -o root -g root -m 0755 "$SOURCE" "$TARGET"

# The verbs come from the installed copy, so the rule always matches the program it allows.
verbs=$(sed -n 's/^VERBS="\([a-z -]*\)"$/\1/p' "$TARGET")
[[ -n "$verbs" ]] || { echo "Could not read the verbs from $TARGET"; exit 1; }
{
  echo "# Lelelilo Agents Manager, full update (install-updater.sh): $user may run these, and only these, as root without a password."
  allowed=""
  for v in $verbs; do allowed+="${allowed:+, }$TARGET $v"; done
  printf 'Cmnd_Alias LAM_UPDATE = %s\n' "$allowed"
  printf '%s ALL=(root) NOPASSWD: LAM_UPDATE\n' "$user"
} > "$RULE.new"
chown root:root "$RULE.new"
chmod 0440 "$RULE.new"
if ! visudo -c -f "$RULE.new"; then
  rm -f -- "$RULE.new"
  echo "The sudo rule did not pass visudo's check, so nothing was changed in /etc/sudoers.d."
  exit 1
fi
mv -f -- "$RULE.new" "$RULE"

for old in "${BEFORE[@]}"; do
  if [[ -e "$old" ]]; then rm -f -- "$old"; echo "Removed $old (from before the app was renamed)."; fi
done

if runuser -u "$user" -- sudo -n "$TARGET" check > /dev/null 2>&1; then
  echo "Done. The Update PC button in the Agents Manager can now update everything."
else
  echo "Installed, but $user still cannot run it without a password. Check /etc/sudoers for an earlier rule that overrides it."
  exit 1
fi
