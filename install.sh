#!/usr/bin/env bash
# Install Lelelilo Agents Manager as a per-user service that starts when you log in. Undo with ./uninstall.sh
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
UNIT_DIR="$HOME/.config/systemd/user"
APPS_DIR="$HOME/.local/share/applications"

mkdir -p "$UNIT_DIR" "$APPS_DIR"
sed "s|@DIR@|$HERE|g" "$HERE/lelelilo-agents-manager.service" > "$UNIT_DIR/lelelilo-agents-manager.service"

URL="$(cd "$HERE" && python3 -m agents_manager url | head -n 1)"
cat > "$APPS_DIR/lelelilo-agents-manager.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Lelelilo Agents Manager
Comment=Every coding agent on this PC, and the PC's health
Exec=xdg-open $URL
Icon=$HERE/agents_manager/static/app-icon.svg
Terminal=false
Categories=System;Monitor;
DESKTOP

systemctl --user daemon-reload
systemctl --user enable lelelilo-agents-manager.service
systemctl --user restart lelelilo-agents-manager.service
systemctl --user --no-pager --lines=0 status lelelilo-agents-manager.service || true

echo
echo "Lelelilo Agents Manager is running. Open:"
(cd "$HERE" && python3 -m agents_manager url | sed 's/^/  /')
echo
echo "It is also in your applications menu as \"Lelelilo Agents Manager\"."
