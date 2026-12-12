"""Background process: watches schedules, closes apps during blocks and shows the
tray icon. It runs for the whole session (systemd starts it at login)."""
from __future__ import annotations

import os
import subprocess
import sys
import time

from . import core, i18n
from .i18n import _

INTERVAL = 2  # seconds between checks
NOTIFY_GAP = 20  # minimum seconds between two "I closed X" notifications


class Watcher:
    """One check every INTERVAL seconds. Knows nothing about the UI."""

    def __init__(self):
        self.last_notice = 0.0
        self.last_phase: tuple | None = None

    def step(self) -> dict | None:
        """Run one check. Returns the running block (or None)."""
        state = core.load_state()
        if not state and core.block_expired():
            core.finish(completed=True)
            core.notify(_("Block finished"), _("You can open anything again."), sound="complete")
            self.last_phase = None

        if not state:
            config = core.load_config()
            hit = core.active_schedule(config)
            if hit:
                schedule, end = hit
                state = core.start_schedule(config, schedule, end)
                if state:
                    core.notify(_("“{name}” started", name=schedule["name"]),
                                _("Blocking {list} until {time}.",
                                  list=state["list"], time=schedule["end"]), sound="bell")
        if not state:
            self.last_phase = None
            return None

        phase = core.current_phase(state)
        key = (state["start"], phase["start"], phase["kind"])
        if self.last_phase and key != self.last_phase:
            self._announce(phase)
        self.last_phase = key

        if phase["kind"] == "block":
            closed = core.close_apps(state["apps"])
            if closed:
                if time.time() - self.last_notice > NOTIFY_GAP:
                    core.notify(_("App blocked"),
                                _("Closed {apps}. {time} left.", apps=", ".join(closed),
                                  time=core.fmt_clock(phase["end"] - time.time())))
                    self.last_notice = time.time()
        return state

    @staticmethod
    def _announce(phase: dict):
        minutes = round((phase["end"] - phase["start"]) / 60)
        if phase["kind"] == "break":
            core.notify(_("Break"), _("{m} free minutes. Open whatever you like.", m=minutes),
                        urgent=True, sound="complete")
        else:
            core.notify(_("Back to blocking: round {n} of {total}",
                          n=phase["round"], total=phase["rounds"]),
                        _("{m} minutes.", m=minutes), urgent=True, sound="bell")


def _with_tray(watcher: Watcher) -> bool:
    """Main loop with a tray icon. Returns False if there is no tray."""
    if not (os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY")):
        return False
    try:
        from PyQt6.QtCore import QTimer
        from PyQt6.QtGui import QAction, QIcon
        from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon
    except ImportError:
        return False

    app = QApplication(sys.argv[:1])
    app.setApplicationName("Pestillo")
    app.setDesktopFileName("pestillo")
    app.setQuitOnLastWindowClosed(False)
    if not QSystemTrayIcon.isSystemTrayAvailable():
        return False

    # Icons from files (not theme names) so KDE can't lose them in its icon cache.
    icons = {"block": QIcon(str(core.ICON)), "break": QIcon(str(core.ICON_BREAK)),
             None: QIcon(str(core.ICON_IDLE))}
    tray = QSystemTrayIcon(icons[None])
    menu = QMenu()
    status = QAction("")
    status.setEnabled(False)
    more = QAction("")
    quick = [(QAction(""), m) for m in (25, 50, 90)]
    open_window = QAction("")
    quit_action = QAction("")
    menu.addAction(status)
    menu.addSeparator()
    menu.addAction(more)
    for action, _m in quick:
        menu.addAction(action)
    menu.addSeparator()
    menu.addAction(open_window)
    menu.addAction(quit_action)

    def show_window():
        subprocess.Popen([sys.executable, "-m", "pestillo"], start_new_session=True)

    def quick_start(minutes):
        config = core.load_config()
        lst = core.find_list(config, config["last"]["list"]) or config["lists"][0]
        if lst["apps"] and not core.load_state():
            core.start_timer(minutes, lst["apps"], lst["name"])
            paint(core.load_state())

    def quit_daemon():
        # Only offered while nothing is blocked. Exit code 0, so systemd won't restart
        # it; it comes back at the next login or when the window is opened.
        if not core.load_state():
            tray.hide()
            app.quit()

    for action, m in quick:
        action.triggered.connect(lambda _c, m=m: quick_start(m))
    more.triggered.connect(lambda: (core.extend(core.load_config()["extend_minutes"]),
                                    paint(core.load_state())))
    open_window.triggered.connect(show_window)
    quit_action.triggered.connect(quit_daemon)
    tray.activated.connect(
        lambda r: show_window() if r == QSystemTrayIcon.ActivationReason.Trigger else None)
    tray.setContextMenu(menu)

    def paint(state):
        config = core.load_config()
        i18n.set_language(config.get("language"))  # follows changes made in Settings
        for action, m in quick:
            action.setText(_("Block for {m} min", m=m))
        open_window.setText(_("Open Pestillo"))
        quit_action.setText(_("Quit"))
        if state:
            phase = core.current_phase(state)
            left = core.fmt_clock(phase["end"] - time.time())
            if phase["kind"] == "break":
                text = _("Break: {time} left", time=left)
            elif phase["rounds"] > 1:
                text = _("Round {n}/{total}: {time} left", n=phase["round"],
                         total=phase["rounds"], time=left)
            else:
                text = _("Blocking: {time} left", time=left)
            tray.setIcon(icons[phase["kind"]])
            tray.setToolTip(f"Pestillo\n{text}\n{state.get('list') or ''}")
            status.setText(text)
            more.setText(_("Add {m} min", m=config["extend_minutes"]))
            more.setVisible(True)
            for action, _m in quick:
                action.setVisible(False)
            quit_action.setVisible(False)
            tray.setVisible(True)
        else:
            text = _("Not blocking · today {time}", time=core.fmt_minutes(core.minutes_today()))
            tray.setIcon(icons[None])
            tray.setToolTip(f"Pestillo\n{text}")
            status.setText(text)
            more.setVisible(False)
            for action, _m in quick:
                action.setVisible(True)
            quit_action.setVisible(True)
            tray.setVisible(bool(config.get("tray_always", True)))

    clock = QTimer()
    clock.timeout.connect(lambda: paint(core.load_state()))
    clock.start(1000)
    guard = QTimer()
    guard.timeout.connect(lambda: paint(watcher.step()))
    guard.start(INTERVAL * 1000)
    paint(watcher.step())
    app.exec()
    return True


def main() -> int:
    if core.daemon_running():
        return 0
    core.STATE_DIR.mkdir(parents=True, exist_ok=True)
    core.PIDFILE.write_text(str(os.getpid()))
    watcher = Watcher()
    try:
        if not _with_tray(watcher):
            while True:
                watcher.step()
                time.sleep(INTERVAL)
    finally:
        core.PIDFILE.unlink(missing_ok=True)
    return 0
