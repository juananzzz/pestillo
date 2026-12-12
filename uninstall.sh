#!/bin/sh
# Uninstall Pestillo. Your settings and history stay in ~/.config/pestillo
# and ~/.local/share/pestillo; delete them by hand if you want.
set -eu

DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
CONFIG="${XDG_CONFIG_HOME:-$HOME/.config}"

if PYTHONPATH="$DATA/pestillo/app" python3 -c \
   "import sys; from pestillo import core; sys.exit(0 if core.load_state() else 1)" 2>/dev/null; then
    echo "A block is running. Stop it first (or wait until it ends)."
    exit 1
fi

if command -v systemctl >/dev/null; then
    systemctl --user disable --now pestillo.service 2>/dev/null || true
    rm -f "$CONFIG/systemd/user/pestillo.service"
    systemctl --user daemon-reload 2>/dev/null || true
fi
rm -rf "$DATA/pestillo/app"
rm -f "$HOME/.local/bin/pestillo" \
      "$DATA/applications/pestillo.desktop" \
      "$DATA/metainfo/io.github.juananzzz.Pestillo.metainfo.xml" \
      "$DATA/icons/hicolor/scalable/apps/pestillo.svg" \
      "$CONFIG/autostart/pestillo.desktop"
echo "Pestillo uninstalled."
