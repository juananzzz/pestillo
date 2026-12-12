#!/bin/sh
# Install Pestillo for the current user (no sudo needed).
set -eu

ROOT="$(cd "$(dirname "$0")" && pwd)"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
CONFIG="${XDG_CONFIG_HOME:-$HOME/.config}"
DEST="$DATA/pestillo/app"
BIN="$HOME/.local/bin/pestillo"

missing=""
python3 -c "import psutil" 2>/dev/null || missing="$missing psutil"
python3 -c "import PyQt6.QtWidgets" 2>/dev/null || missing="$missing PyQt6"
if [ -n "$missing" ]; then
    echo "Missing Python modules:$missing"
    echo "  Arch:          sudo pacman -S python-psutil python-pyqt6"
    echo "  Debian/Ubuntu: sudo apt install python3-psutil python3-pyqt6"
    echo "  Fedora:        sudo dnf install python3-psutil python3-pyqt6"
    exit 1
fi

echo "Copying files to $DEST"
rm -rf "$DEST"
mkdir -p "$DEST" "$(dirname "$BIN")"
cp -r "$ROOT/src/pestillo" "$DEST/"
find "$DEST" -name __pycache__ -type d -exec rm -rf {} +

cat > "$BIN" <<SCRIPT
#!/bin/sh
PYTHONPATH="$DEST\${PYTHONPATH:+:\$PYTHONPATH}" exec python3 -m pestillo "\$@"
SCRIPT
chmod +x "$BIN"

echo "Adding the menu entry"
ICON="$DEST/pestillo/icons/pestillo.svg"
mkdir -p "$DATA/applications" "$DATA/icons/hicolor/scalable/apps"
cp "$ICON" "$DATA/icons/hicolor/scalable/apps/pestillo.svg"
# Absolute icon path, so the desktop doesn't depend on its icon cache.
sed -e "s|@BIN@|$BIN|" -e "s|@ICON@|$ICON|" "$ROOT/data/pestillo.desktop" \
    > "$DATA/applications/pestillo.desktop"
mkdir -p "$DATA/metainfo"
cp "$ROOT/data/io.github.juananzzz.Pestillo.metainfo.xml" "$DATA/metainfo/"
command -v update-desktop-database >/dev/null && update-desktop-database "$DATA/applications" || true
command -v kbuildsycoca6 >/dev/null && kbuildsycoca6 >/dev/null 2>&1 || true

if command -v systemctl >/dev/null && systemctl --user show-environment >/dev/null 2>&1; then
    echo "Installing the systemd user service"
    mkdir -p "$CONFIG/systemd/user"
    sed "s|@BIN@|$BIN|" "$ROOT/data/pestillo.service" > "$CONFIG/systemd/user/pestillo.service"
    systemctl --user daemon-reload
    systemctl --user enable pestillo.service >/dev/null 2>&1 || true
    systemctl --user restart pestillo.service >/dev/null 2>&1 || true
else
    echo "No systemd user session: using autostart instead"
    mkdir -p "$CONFIG/autostart"
    cat > "$CONFIG/autostart/pestillo.desktop" <<AUTO
[Desktop Entry]
Type=Application
Name=Pestillo
Exec=$BIN daemon
Icon=$ICON
NoDisplay=true
AUTO
fi

echo "Done. Open Pestillo from the app menu or run: pestillo"
case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *) echo "Note: ~/.local/bin is not in your PATH.";; esac
