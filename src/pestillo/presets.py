"""Ready-made lists. Each app has its Flatpak id and its native process names;
apps that aren't installed are simply ignored."""
from __future__ import annotations

import copy

from .i18n import _


def _app(name: str, flatpak: str, *processes: str) -> dict:
    return {"name": name, "icon": flatpak, "flatpak": flatpak, "processes": list(processes)}


BROWSERS = [
    _app("Google Chrome", "com.google.Chrome", "chrome", "google-chrome", "google-chrome-stable"),
    _app("Chromium", "org.chromium.Chromium", "chromium"),
    _app("Firefox", "org.mozilla.firefox", "firefox", "firefox-bin"),
    _app("Brave", "com.brave.Browser", "brave"),
    _app("Microsoft Edge", "com.microsoft.Edge", "msedge"),
    _app("Opera", "com.opera.Opera", "opera"),
    _app("Vivaldi", "com.vivaldi.Vivaldi", "vivaldi-bin"),
    _app("LibreWolf", "io.gitlab.librewolf-community", "librewolf"),
    _app("Zen Browser", "app.zen_browser.zen", "zen", "zen-bin"),
    _app("GNOME Web", "org.gnome.Epiphany", "epiphany"),
    _app("Falkon", "org.kde.falkon", "falkon"),
]

GAMES = [
    _app("Steam", "com.valvesoftware.Steam", "steam"),
    _app("Epic Games & GOG (Heroic)", "com.heroicgameslauncher.hgl", "heroic"),
    _app("Lutris", "net.lutris.Lutris", "lutris"),
    _app("Minecraft", "com.mojang.Minecraft", "minecraft-launcher"),
]

MESSAGING = [
    _app("Discord", "com.discordapp.Discord", "Discord", "discord"),
    _app("WhatsApp", "com.rtosta.zapzap", "zapzap"),
    _app("Telegram", "org.telegram.desktop", "Telegram", "telegram-desktop"),
    _app("Signal", "org.signal.Signal", "signal-desktop"),
]


def _everything() -> list[dict]:
    seen, out = set(), []
    for group in (BROWSERS, GAMES, MESSAGING):
        for app in group:
            if app["name"] not in seen:
                seen.add(app["name"])
                out.append(app)
    return out


_APPS = {"browsers": BROWSERS, "games": GAMES, "messaging": MESSAGING,
         "everything": _everything()}


def title(key: str) -> str:
    """List name in the current language."""
    return {"browsers": _("Browsers"), "games": _("Games"), "messaging": _("Messaging"),
            "everything": _("Everything")}[key]


KEYS = list(_APPS)


def preset(key: str) -> dict:
    return {"name": title(key), "apps": copy.deepcopy(_APPS[key])}


def all_lists() -> list[dict]:
    return [preset(k) for k in KEYS]


def apps_of(key: str) -> list[dict]:
    return _APPS[key]
