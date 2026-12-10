#!/usr/bin/env bash
# Stop Lelelilo Agents Manager and remove what install.sh added. Your settings and history are left in place.
set -euo pipefail
systemctl --user disable --now lelelilo-agents-manager.service lelelilo-agents-manager-terminal.service 2>/dev/null || true
systemctl --user disable lelelilo-agents-manager-restore.service 2>/dev/null || true
rm -f "$HOME/.config/systemd/user/lelelilo-agents-manager.service" "$HOME/.config/systemd/user/lelelilo-agents-manager-terminal.service" \
      "$HOME/.config/systemd/user/lelelilo-agents-manager-restore.service" "$HOME/.local/share/applications/lelelilo-agents-manager.desktop"
systemctl --user daemon-reload
echo "Lelelilo Agents Manager is stopped and no longer starts at login."
echo "Settings (if any): ~/.config/lelelilo-agents-manager/    History: ~/.local/state/lelelilo-agents-manager/"
