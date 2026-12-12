"""Find installed apps (.desktop files) so they can be added to a list."""
from __future__ import annotations

import configparser
import os
import shlex
from pathlib import Path

from . import i18n


def desktop_dirs() -> list[Path]:
    data = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local/share")
    system = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    dirs = [data, *system.split(":"),
            str(Path.home() / ".local/share/flatpak/exports/share"),
            "/var/lib/flatpak/exports/share"]
    seen, out = set(), []
    for d in dirs:
        p = Path(d) / "applications"
        if p.is_dir() and p.resolve() not in seen:
            seen.add(p.resolve())
            out.append(p)
    return out


def parse_desktop(path: Path) -> dict | None:
    """Turn a .desktop file into a list entry, or None if it isn't a usable app."""
    cp = configparser.ConfigParser(interpolation=None, strict=False)
    cp.optionxform = str
    try:
        cp.read(path, encoding="utf-8")
    except (configparser.Error, UnicodeDecodeError, OSError):
        return None
    if "Desktop Entry" not in cp:
        return None
    e = cp["Desktop Entry"]
    if e.get("Type") != "Application" or e.get("NoDisplay") == "true" or e.get("Hidden") == "true":
        return None
    name = e.get(f"Name[{i18n.current()}]") or e.get("Name")
    if not name or not e.get("Exec"):
        return None

    app = {"name": name, "icon": e.get("Icon", "")}
    flatpak = e.get("X-Flatpak")
    if flatpak:
        app["flatpak"] = flatpak
        app["processes"] = []
        return app
    try:
        parts = shlex.split(e["Exec"])
    except ValueError:
        return None
    parts = [x for x in parts if "=" not in x and x != "env"]  # skip "env VAR=x"
    if not parts:
        return None
    app["processes"] = [os.path.basename(parts[0])]
    return app


def installed_apps() -> list[dict]:
    found: dict[str, dict] = {}
    for folder in desktop_dirs():
        for path in sorted(folder.glob("*.desktop")):
            if path.name in found:  # the user's copy wins over the system one
                continue
            app = parse_desktop(path)
            if app:
                found[path.name] = app
    return sorted(found.values(), key=lambda a: a["name"].lower())
