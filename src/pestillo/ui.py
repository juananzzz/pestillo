"""Main window (PyQt6)."""
from __future__ import annotations

import subprocess
import sys
import time
from datetime import datetime

from PyQt6.QtCore import QRectF, Qt, QTime, QTimer
from PyQt6.QtGui import QColor, QFont, QIcon, QPainter, QPalette
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QDialog,
                             QDialogButtonBox, QFormLayout, QGridLayout, QGroupBox,
                             QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget,
                             QListWidgetItem, QMenu, QMessageBox, QPushButton, QRadioButton,
                             QSizePolicy, QSpinBox, QStackedWidget, QTabWidget, QTimeEdit,
                             QVBoxLayout, QWidget)

from . import __version__, core, i18n, presets
from .apps import installed_apps
from .i18n import _

INSTANCE = "pestillo-window"
CENTER = Qt.AlignmentFlag.AlignCenter


def theme_icon(name: str, fallback: str = "application-x-executable") -> QIcon:
    return QIcon.fromTheme(name or fallback, QIcon.fromTheme(fallback))


def muted(text: str = "", size: int | None = None) -> QLabel:
    label = QLabel(text, wordWrap=True)
    label.setStyleSheet(f"color: gray;{f' font-size: {size}pt;' if size else ''}")
    return label


def info(parent, text: str):
    QMessageBox.information(parent, "Pestillo", text)


def ok_cancel(dialog: QDialog, on_ok=None) -> QDialogButtonBox:
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                               | QDialogButtonBox.StandardButton.Cancel)
    buttons.button(QDialogButtonBox.StandardButton.Ok).setText(_("OK"))
    buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(_("Cancel"))
    buttons.accepted.connect(on_ok or dialog.accept)
    buttons.rejected.connect(dialog.reject)
    return buttons


def ask_yes_no(parent, title: str, text: str, yes: str, no: str) -> bool:
    """Question box whose default (Enter/Esc) answer is always the safe one: no."""
    box = QMessageBox(QMessageBox.Icon.Question, title, text, parent=parent)
    yes_button = box.addButton(yes, QMessageBox.ButtonRole.DestructiveRole)
    no_button = box.addButton(no, QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(no_button)
    box.setEscapeButton(no_button)
    box.exec()
    return box.clickedButton() is yes_button


# ======================================================================
# Dialogs
# ======================================================================

class PickInstalledApp(QDialog):
    """Installed apps with a search box."""

    def __init__(self, parent, already: set[str]):
        super().__init__(parent)
        self.setWindowTitle(_("Add app"))
        self.resize(380, 480)
        lay = QVBoxLayout(self)
        self.search = QLineEdit(placeholderText=_("Search…"))
        self.list = QListWidget()
        lay.addWidget(self.search)
        lay.addWidget(self.list)
        lay.addWidget(ok_cancel(self))
        for app in installed_apps():
            if app["name"] in already:
                continue
            item = QListWidgetItem(theme_icon(app.get("icon", "")), app["name"])
            item.setData(Qt.ItemDataRole.UserRole, app)
            self.list.addItem(item)
        self.search.textChanged.connect(self.filter)
        self.list.itemDoubleClicked.connect(self.accept)
        self.search.setFocus()

    def filter(self, text: str):
        text = text.lower()
        first = None
        for i in range(self.list.count()):
            item = self.list.item(i)
            hidden = text not in item.text().lower()
            item.setHidden(hidden)
            if not hidden and first is None:
                first = item
        if first:
            self.list.setCurrentItem(first)

    def chosen(self) -> dict | None:
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None


class ManualApp(QDialog):
    """For programs without a menu entry: name and process names."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(_("Add manually"))
        form = QFormLayout(self)
        self.name = QLineEdit(placeholderText="Steam")
        self.processes = QLineEdit(placeholderText="steam, steamwebhelper")
        self.flatpak = QLineEdit(placeholderText=_("(optional) com.valvesoftware.Steam"))
        form.addRow(_("Name"), self.name)
        form.addRow(_("Processes"), self.processes)
        form.addRow(_("Flatpak"), self.flatpak)
        form.addRow(muted(_("See running processes with: ps -eo comm | sort -u"), 9))
        form.addRow(ok_cancel(self))

    def app(self) -> dict | None:
        name = self.name.text().strip()
        processes = [p.strip() for p in self.processes.text().split(",") if p.strip()]
        flatpak = self.flatpak.text().strip()
        if not name or not (processes or flatpak):
            return None
        app = {"name": name, "processes": processes, "icon": flatpak or processes[0]}
        if flatpak:
            app["flatpak"] = flatpak
        return app


class EditSchedule(QDialog):
    def __init__(self, parent, config: dict, schedule: dict | None = None):
        super().__init__(parent)
        self.setWindowTitle(_("Schedule"))
        s = schedule or {"name": "", "days": [0, 1, 2, 3, 4], "start": "09:00", "end": "13:00",
                         "list": config["lists"][0]["name"], "strict": False, "enabled": True}
        form = QFormLayout(self)
        self.name = QLineEdit(s["name"], placeholderText=_("Mornings"))
        form.addRow(_("Name"), self.name)

        row = QHBoxLayout()
        self.days = []
        for i, d in enumerate(core.day_names()):
            c = QCheckBox(d)
            c.setChecked(i in s["days"])
            self.days.append(c)
            row.addWidget(c)
        form.addRow(_("Days"), row)

        self.start = QTimeEdit(QTime.fromString(s["start"], "HH:mm"), displayFormat="HH:mm")
        self.end = QTimeEdit(QTime.fromString(s["end"], "HH:mm"), displayFormat="HH:mm")
        row = QHBoxLayout()
        row.addWidget(self.start)
        row.addWidget(QLabel("–"))
        row.addWidget(self.end)
        form.addRow(_("Hours"), row)

        self.list = QComboBox()
        self.list.addItems([l["name"] for l in config["lists"]])
        self.list.setCurrentText(s["list"])
        form.addRow(_("List"), self.list)
        self.strict = QCheckBox(_("Strict (can't be stopped)"))
        self.strict.setChecked(s.get("strict", False))
        form.addRow("", self.strict)
        form.addRow(ok_cancel(self, self.validate))
        self.enabled = s.get("enabled", True)

    def validate(self):
        if not self.name.text().strip():
            info(self, _("Give it a name."))
        elif not any(c.isChecked() for c in self.days):
            info(self, _("Pick at least one day."))
        elif self.end.time() <= self.start.time():
            info(self, _("The end time must be after the start time."))
        else:
            self.accept()

    def schedule(self) -> dict:
        return {"name": self.name.text().strip(),
                "days": [i for i, c in enumerate(self.days) if c.isChecked()],
                "start": self.start.time().toString("HH:mm"),
                "end": self.end.time().toString("HH:mm"),
                "list": self.list.currentText(),
                "strict": self.strict.isChecked(), "enabled": self.enabled}


# ======================================================================
# Bar chart
# ======================================================================

class Bars(QWidget):
    def __init__(self):
        super().__init__()
        self.data: list[tuple[str, int]] = []
        self.setMinimumHeight(150)

    def set_data(self, data: list[tuple[str, int]]):
        self.data = data
        self.update()

    def paintEvent(self, _event):
        if not self.data:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        text = self.palette().color(QPalette.ColorRole.WindowText)
        faint = QColor(text)
        faint.setAlpha(110)
        green = QColor("#2f9e7e")
        height, width = self.height() - 34, self.width()
        top = max(60, max(m for _l, m in self.data))
        step = width / len(self.data)
        font = p.font()
        font.setPointSizeF(max(7.0, font.pointSizeF() - 2))
        p.setFont(font)
        for i, (label, minutes) in enumerate(self.data):
            x = i * step + step * 0.18
            h = height * minutes / top
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(green if i == len(self.data) - 1 else green.darker(130))
            if minutes:
                p.drawRoundedRect(QRectF(x, 14 + height - h, step * 0.64, max(h, 2)), 3, 3)
            p.setPen(faint)
            p.drawText(QRectF(i * step, self.height() - 18, step, 16), CENTER, label)
            if minutes:
                p.setPen(text)
                value = f"{minutes / 60:.1f}h" if minutes >= 60 else f"{minutes}"
                p.drawText(QRectF(i * step, 14 + height - h - 15, step, 14), CENTER, value)


# ======================================================================
# Tabs
# ======================================================================

class BlockTab(QWidget):
    def __init__(self, window: "Window"):
        super().__init__()
        self.w = window
        self.stack = QStackedWidget()
        self.stack.addWidget(self._setup_page())
        self.stack.addWidget(self._running_page())
        QVBoxLayout(self).addWidget(self.stack)

    # ----- setting up a block -----

    def _setup_page(self) -> QWidget:
        c = self.w.config
        page = QWidget()
        lay = QVBoxLayout(page)

        lay.addWidget(QLabel(f"<b>{_('List')}</b>"))
        self.list_combo = QComboBox()
        lay.addWidget(self.list_combo)
        self.list_summary = muted(size=9)
        lay.addWidget(self.list_summary)
        self.list_combo.currentTextChanged.connect(self._summarize_list)

        lay.addWidget(QLabel(f"<b>{_('Mode')}</b>"))
        row = QHBoxLayout()
        self.timer_radio = QRadioButton(_("Timer"))
        self.pomodoro_radio = QRadioButton(_("Pomodoro (with breaks)"))
        group = QButtonGroup(page)
        group.addButton(self.timer_radio)
        group.addButton(self.pomodoro_radio)
        row.addWidget(self.timer_radio)
        row.addWidget(self.pomodoro_radio)
        row.addStretch()
        lay.addLayout(row)

        self.options = QStackedWidget()
        timer = QWidget()
        row = QHBoxLayout(timer)
        row.setContentsMargins(0, 0, 0, 0)
        self.minutes = QSpinBox(minimum=1, maximum=720, suffix=" min")
        self.minutes.setValue(int(c["last"]["minutes"]))
        row.addWidget(self.minutes)
        for m in (25, 50, 90, 120):
            b = QPushButton(str(m))
            b.setFixedWidth(46)
            b.clicked.connect(lambda _c, m=m: self.minutes.setValue(m))
            row.addWidget(b)
        self.options.addWidget(timer)

        pomo = QWidget()
        row = QHBoxLayout(pomo)
        row.setContentsMargins(0, 0, 0, 0)
        pc = c["pomodoro"]
        self.work = QSpinBox(minimum=5, maximum=240, suffix=_(" min block"))
        self.work.setValue(pc["work"])
        self.rest = QSpinBox(minimum=1, maximum=60, suffix=_(" min break"))
        self.rest.setValue(pc["break"])
        self.rounds = QSpinBox(minimum=1, maximum=12, suffix=_(" rounds"))
        self.rounds.setValue(pc["rounds"])
        for spin in (self.work, self.rest, self.rounds):
            row.addWidget(spin)
            spin.valueChanged.connect(self._summarize_pomodoro)
        self.options.addWidget(pomo)
        self.options.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        lay.addWidget(self.options)
        self.pomodoro_summary = muted(size=9)
        lay.addWidget(self.pomodoro_summary)

        self.timer_radio.toggled.connect(lambda on: self._mode("timer" if on else "pomodoro"))
        (self.pomodoro_radio if c["last"]["mode"] == "pomodoro" else self.timer_radio).setChecked(True)
        self._mode(c["last"]["mode"])

        self.strict = QCheckBox(_("Strict mode: can't be stopped early"))
        self.strict.setChecked(c["last"].get("strict", False))
        lay.addWidget(self.strict)

        lay.addStretch()
        start = QPushButton(theme_icon("media-playback-start"), _("Start block"))
        start.setMinimumHeight(44)
        font = start.font()
        font.setBold(True)
        start.setFont(font)
        start.clicked.connect(self.start)
        lay.addWidget(start)
        self.today = muted()
        self.today.setAlignment(CENTER)
        lay.addWidget(self.today)
        self.reload_lists()
        return page

    def reload_lists(self):
        current = self.list_combo.currentText() or self.w.config["last"]["list"]
        self.list_combo.blockSignals(True)
        self.list_combo.clear()
        self.list_combo.addItems([l["name"] for l in self.w.config["lists"]])
        self.list_combo.setCurrentText(current)
        self.list_combo.blockSignals(False)
        self._summarize_list(self.list_combo.currentText())

    def _summarize_list(self, name: str):
        lst = core.find_list(self.w.config, name)
        apps = [a["name"] for a in lst["apps"]] if lst else []
        self.list_summary.setText(", ".join(apps) if apps
                                  else _("This list is empty: add apps in “Lists”."))

    def _mode(self, mode: str):
        self.options.setCurrentIndex(1 if mode == "pomodoro" else 0)
        self.pomodoro_summary.setVisible(mode == "pomodoro")
        self._summarize_pomodoro()

    def _summarize_pomodoro(self):
        w, r, n = self.work.value(), self.rest.value(), self.rounds.value()
        total = w * n + r * (n - 1)
        end = datetime.fromtimestamp(time.time() + total * 60).strftime("%H:%M")
        self.pomodoro_summary.setText(_("{time} blocked in {n} rounds; ends at {end}.",
                                        time=core.fmt_minutes(w * n), n=n, end=end))

    def start(self):
        c = self.w.config
        lst = core.find_list(c, self.list_combo.currentText())
        if not lst or not lst["apps"]:
            info(self, _("That list has no apps. Add some in the “Lists” tab."))
            return
        strict = self.strict.isChecked()
        if strict and not ask_yes_no(self, _("Strict mode"),
                                     _("In strict mode you can't stop the block until it ends. "
                                       "Are you sure?"), _("Start"), _("Cancel")):
            return
        pomodoro = self.pomodoro_radio.isChecked()
        c["last"] = {"list": lst["name"], "mode": "pomodoro" if pomodoro else "timer",
                     "minutes": self.minutes.value(), "strict": strict}
        if pomodoro:
            c["pomodoro"] = {"work": self.work.value(), "break": self.rest.value(),
                             "rounds": self.rounds.value()}
            core.start_pomodoro(self.work.value(), self.rest.value(), self.rounds.value(),
                                lst["apps"], lst["name"], strict)
        else:
            core.start_timer(self.minutes.value(), lst["apps"], lst["name"], strict)
        core.save_config(c)
        core.ensure_daemon()
        self.w.refresh()

    # ----- block running -----

    def _running_page(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.addStretch()
        self.title = QLabel(alignment=CENTER)
        font = self.title.font()
        font.setPointSize(font.pointSize() + 2)
        self.title.setFont(font)
        self.clock = QLabel(alignment=CENTER)
        font = QFont()
        font.setPointSize(44)
        font.setBold(True)
        self.clock.setFont(font)
        self.total = muted()
        self.total.setAlignment(CENTER)
        self.blocked = QLabel(alignment=CENTER, wordWrap=True)
        for widget in (self.title, self.clock, self.total, self.blocked):
            lay.addWidget(widget)
        lay.addSpacing(10)
        self.extend_button = QPushButton(theme_icon("list-add"), "")
        self.extend_button.clicked.connect(
            lambda: (core.extend(self.w.config["extend_minutes"]), self.w.refresh()))
        lay.addWidget(self.extend_button)
        note = muted(_("You can close this window: the block keeps running in the background "
                       "(tray icon) and survives a reboot."), 9)
        note.setAlignment(CENTER)
        lay.addWidget(note)
        lay.addStretch()
        self.stop_button = QPushButton(_("Stop early…"))
        self.stop_button.setFlat(True)
        self.stop_button.clicked.connect(self.stop)
        self.strict_note = muted(_("Strict mode: can't be stopped."), 9)
        self.strict_note.setAlignment(CENTER)
        lay.addWidget(self.stop_button)
        lay.addWidget(self.strict_note)
        return page

    def stop(self):
        state = core.load_state()
        if not core.can_stop(state):
            return
        left = core.fmt_clock(state["end"] - time.time())
        for question in (_("Are you sure you want to stop? {time} left.", time=left),
                         _("Really? It will be recorded as stopped.")):
            if not ask_yes_no(self, _("Stop the block"), question, _("Stop"), _("Keep going")):
                return
        core.finish(completed=False)
        self.w.refresh()

    def refresh(self, state: dict | None):
        if not state:
            self.stack.setCurrentIndex(0)
            today = core.minutes_today()
            self.today.setText(_("Today: {time}", time=core.fmt_minutes(today)) if today else "")
            if self.pomodoro_radio.isChecked():
                self._summarize_pomodoro()
            return
        self.stack.setCurrentIndex(1)
        phase = core.current_phase(state)
        now = time.time()
        source = state.get("source", "")
        if phase["kind"] == "break":
            self.title.setText(_("Break"))
        elif phase["rounds"] > 1:
            self.title.setText(_("Blocking · round {n} of {total}",
                                 n=phase["round"], total=phase["rounds"]))
        elif source.startswith("schedule:"):
            self.title.setText(_("Schedule “{name}”", name=source.split(":", 1)[1]))
        else:
            self.title.setText(_("Blocking"))
        self.clock.setText(core.fmt_clock(phase["end"] - now))
        end = datetime.fromtimestamp(state["end"]).strftime("%H:%M")
        self.total.setText(_("Ends at {end}", end=end) if phase["rounds"] <= 1 else
                           _("Everything ends at {end} ({time} left)", end=end,
                             time=core.fmt_clock(state["end"] - now)))
        names = state.get("list") or ", ".join(a["name"] for a in state["apps"])
        self.blocked.setText(_("Free during the break: {apps}", apps=names)
                             if phase["kind"] == "break" else _("Blocked: {apps}", apps=names))
        self.extend_button.setText(_("Add {m} min", m=self.w.config["extend_minutes"]))
        strict = bool(state.get("strict"))
        self.stop_button.setVisible(not strict)
        self.strict_note.setVisible(strict)


class ListsTab(QWidget):
    def __init__(self, window: "Window"):
        super().__init__()
        self.w = window
        lay = QHBoxLayout(self)

        left = QVBoxLayout()
        left.addWidget(QLabel(f"<b>{_('Lists')}</b>"))
        self.lists = QListWidget()
        left.addWidget(self.lists)
        row = QHBoxLayout()
        for text, icon, fn in ((_("New"), "list-add", self.new),
                               (_("Rename"), "edit-rename", self.rename),
                               (_("Delete"), "list-remove", self.delete)):
            b = QPushButton(theme_icon(icon), text)
            b.clicked.connect(fn)
            row.addWidget(b)
        left.addLayout(row)
        preset = QPushButton(theme_icon("bookmark-new"), _("Add a ready-made list"))
        menu = QMenu(preset)
        for key in presets.KEYS:
            menu.addAction(presets.title(key), lambda k=key: self.add_preset(k))
        preset.setMenu(menu)
        left.addWidget(preset)
        lay.addLayout(left, 2)

        right = QVBoxLayout()
        right.addWidget(QLabel(f"<b>{_('Apps in this list')}</b>"))
        self.apps = QListWidget()
        right.addWidget(self.apps)
        row = QHBoxLayout()
        for text, icon, fn in ((_("Installed…"), "list-add", self.add_installed),
                               (_("Manually…"), "document-edit", self.add_manual),
                               (_("Remove"), "list-remove", self.remove_app)):
            b = QPushButton(theme_icon(icon), text)
            b.clicked.connect(fn)
            row.addWidget(b)
        right.addLayout(row)
        self.clean = QPushButton(theme_icon("edit-clear"), _("Remove the ones not installed"))
        self.clean.clicked.connect(self.remove_missing)
        right.addWidget(self.clean)
        right.addWidget(muted(_("Changes apply to the next block, not the one running."), 9))
        lay.addLayout(right, 3)

        self.lists.currentRowChanged.connect(self.show_apps)
        self.reload()

    def _current(self) -> dict | None:
        row = self.lists.currentRow()
        return self.w.config["lists"][row] if 0 <= row < len(self.w.config["lists"]) else None

    def reload(self, select: int = 0):
        self.lists.clear()
        for l in self.w.config["lists"]:
            self.lists.addItem(f"{l['name']}  ({len(l['apps'])})")
        if self.w.config["lists"]:
            self.lists.setCurrentRow(min(select, len(self.w.config["lists"]) - 1))
        self.show_apps()

    def show_apps(self, *_args):
        self.apps.clear()
        missing = 0
        for app in (self._current() or {}).get("apps", []):
            item = QListWidgetItem(theme_icon(app.get("icon", "")), app["name"])
            if not core.is_installed(app):
                missing += 1
                item.setText(_("{app}  (not installed)", app=app["name"]))
                item.setForeground(QColor("gray"))
            self.apps.addItem(item)
        self.clean.setVisible(missing > 0)

    def _save(self):
        row = self.lists.currentRow()
        core.save_config(self.w.config)
        self.reload(row)
        self.w.lists_changed()

    def _ask_name(self, title: str, current: str = "") -> str | None:
        name, ok = QInputDialog.getText(self, title, _("List name:"), text=current)
        name = name.strip()
        if not ok or not name:
            return None
        if name != current and core.find_list(self.w.config, name):
            info(self, _("There is already a list with that name."))
            return None
        return name

    def new(self):
        name = self._ask_name(_("New list"))
        if name:
            self.w.config["lists"].append({"name": name, "apps": []})
            core.save_config(self.w.config)
            self.reload(len(self.w.config["lists"]) - 1)
            self.w.lists_changed()

    def rename(self):
        lst = self._current()
        if not lst:
            return
        name = self._ask_name(_("Rename list"), lst["name"])
        if name and name != lst["name"]:
            old = lst["name"]
            lst["name"] = name
            for s in self.w.config["schedules"]:
                if s.get("list") == old:
                    s["list"] = name
            if self.w.config["last"]["list"] == old:
                self.w.config["last"]["list"] = name
            self._save()

    def delete(self):
        lst = self._current()
        if not lst:
            return
        if len(self.w.config["lists"]) == 1:
            info(self, _("You need at least one list."))
            return
        users = [s["name"] for s in self.w.config["schedules"] if s.get("list") == lst["name"]]
        if users:
            info(self, _("These schedules use it: {names}. Change them first.",
                         names=", ".join(users)))
            return
        if ask_yes_no(self, _("Delete list"), _("Delete “{name}”?", name=lst["name"]),
                      _("Delete"), _("Cancel")):
            self.w.config["lists"].remove(lst)
            self._save()

    def add_preset(self, key: str):
        lst = core.add_preset(self.w.config, key)
        core.save_config(self.w.config)
        self.reload(self.w.config["lists"].index(lst))
        self.w.lists_changed()

    def add_installed(self):
        lst = self._current()
        if not lst:
            return
        dialog = PickInstalledApp(self, {a["name"] for a in lst["apps"]})
        if dialog.exec() and (app := dialog.chosen()):
            lst["apps"].append(app)
            self._save()

    def add_manual(self):
        lst = self._current()
        if not lst:
            return
        dialog = ManualApp(self)
        if dialog.exec():
            app = dialog.app()
            if not app:
                info(self, _("It needs a name and at least one process or Flatpak id."))
                return
            lst["apps"].append(app)
            self._save()

    def remove_app(self):
        lst, row = self._current(), self.apps.currentRow()
        if lst and 0 <= row < len(lst["apps"]):
            del lst["apps"][row]
            self._save()

    def remove_missing(self):
        lst = self._current()
        if lst:
            lst["apps"] = [a for a in lst["apps"] if core.is_installed(a)]
            self._save()


class SchedulesTab(QWidget):
    def __init__(self, window: "Window"):
        super().__init__()
        self.w = window
        lay = QVBoxLayout(self)
        lay.addWidget(muted(_("At these times the block starts by itself. If you stop it, "
                              "that schedule won't come back until the next day.")))
        self.list = QListWidget()
        lay.addWidget(self.list)
        row = QHBoxLayout()
        for text, icon, fn in ((_("New…"), "list-add", self.new),
                               (_("Edit…"), "document-edit", self.edit),
                               (_("Delete"), "list-remove", self.delete)):
            b = QPushButton(theme_icon(icon), text)
            b.clicked.connect(fn)
            row.addWidget(b)
        row.addStretch()
        lay.addLayout(row)
        self.list.itemChanged.connect(self._toggle)
        self.list.itemDoubleClicked.connect(self.edit)
        self.reload()

    def reload(self):
        self.list.blockSignals(True)
        self.list.clear()
        for s in self.w.config["schedules"]:
            strict = f" · {_('strict')}" if s.get("strict") else ""
            item = QListWidgetItem(f"{s['name']}   {core.schedule_label(s)}   [{s['list']}]{strict}")
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if s.get("enabled", True)
                               else Qt.CheckState.Unchecked)
            self.list.addItem(item)
        self.list.blockSignals(False)

    def _toggle(self, item: QListWidgetItem):
        row = self.list.row(item)
        self.w.config["schedules"][row]["enabled"] = item.checkState() == Qt.CheckState.Checked
        core.save_config(self.w.config)

    def new(self):
        dialog = EditSchedule(self, self.w.config)
        if dialog.exec():
            self.w.config["schedules"].append(dialog.schedule())
            core.save_config(self.w.config)
            self.reload()
            core.ensure_daemon()

    def edit(self, *_args):
        row = self.list.currentRow()
        if row < 0:
            return
        dialog = EditSchedule(self, self.w.config, self.w.config["schedules"][row])
        if dialog.exec():
            self.w.config["schedules"][row] = dialog.schedule()
            core.save_config(self.w.config)
            self.reload()

    def delete(self):
        row = self.list.currentRow()
        if row >= 0 and ask_yes_no(self, _("Delete schedule"), _("Delete this schedule?"),
                                   _("Delete"), _("Cancel")):
            del self.w.config["schedules"][row]
            core.save_config(self.w.config)
            self.reload()


class StatsTab(QWidget):
    def __init__(self):
        super().__init__()
        lay = QVBoxLayout(self)
        grid = QGridLayout()
        self.numbers = {}
        for i, (key, label) in enumerate((("today", _("Today")), ("week", _("Last 7 days")),
                                          ("streak", _("Streak (days)")))):
            box = QGroupBox(label)
            inner = QVBoxLayout(box)
            number = QLabel(alignment=CENTER)
            font = number.font()
            font.setPointSize(font.pointSize() + 6)
            font.setBold(True)
            number.setFont(font)
            inner.addWidget(number)
            self.numbers[key] = number
            grid.addWidget(box, 0, i)
        lay.addLayout(grid)
        lay.addWidget(QLabel(f"<b>{_('Last two weeks')}</b> ({_('minutes blocked')})"))
        self.bars = Bars()
        lay.addWidget(self.bars)
        lay.addWidget(QLabel(f"<b>{_('Recent sessions')}</b>"))
        self.sessions = QListWidget()
        lay.addWidget(self.sessions)

    def refresh(self):
        days = core.minutes_per_day(14)
        self.numbers["today"].setText(core.fmt_minutes(days[-1][1]))
        self.numbers["week"].setText(core.fmt_minutes(sum(m for _d, m in days[-7:])))
        self.numbers["streak"].setText(str(core.streak()))
        self.bars.set_data([(str(d.day), m) for d, m in days])
        self.sessions.clear()
        for s in core.recent_sessions(15):
            start = datetime.fromtimestamp(s["start"])
            mins = int(sum(b - a for a, b in s.get("spans", [[s["start"], s["end"]]])) // 60)
            mark = "✓" if s.get("completed") else f"✗ {_('stopped')}"
            lst = f" · {s['list']}" if s.get("list") else ""
            self.sessions.addItem(f"{start:%Y-%m-%d %H:%M}   {core.fmt_minutes(mins)}{lst}   {mark}")


class SettingsTab(QWidget):
    def __init__(self, window: "Window"):
        super().__init__()
        self.w = window
        c = self.w.config
        form = QFormLayout(self)
        self.language = QComboBox()
        self.language.addItem(_("Automatic"), "auto")
        for code, name in i18n.LANGUAGES.items():
            self.language.addItem(name, code)
        self.language.setCurrentIndex(max(0, self.language.findData(c.get("language", "auto"))))
        form.addRow(_("Language"), self.language)
        self.extend = QSpinBox(minimum=1, maximum=120, suffix=" min")
        self.extend.setValue(c["extend_minutes"])
        form.addRow(_("“Add time” button"), self.extend)
        self.tray = QCheckBox(_("Show the tray icon when not blocking"))
        self.tray.setChecked(c.get("tray_always", True))
        form.addRow("", self.tray)
        # Saved right away and allowed during a block: it can't be used to skip one.
        self.notifications = QCheckBox(_("Show notifications"))
        self.notifications.setChecked(c.get("notifications", True))
        self.notifications.toggled.connect(self.save_notifications)
        form.addRow("", self.notifications)
        save = QPushButton(theme_icon("document-save"), _("Save"))
        save.clicked.connect(self.save)
        form.addRow("", save)
        self.locked_note = muted(_("Settings can't be changed during a block."), 9)
        form.addRow("", self.locked_note)
        folder = QPushButton(theme_icon("folder"), _("Open the config folder"))
        folder.clicked.connect(lambda: subprocess.Popen(["xdg-open", str(core.CONFIG_DIR)]))
        form.addRow("", folder)
        form.addRow("", muted(f"Pestillo {__version__}", 9))
        self.fields = (self.language, self.extend, self.tray, save)

    def save(self):
        if core.load_state():
            return
        c = self.w.config
        language = self.language.currentData()
        changed = language != c.get("language", "auto")
        c["language"] = language
        c["extend_minutes"] = self.extend.value()
        c["tray_always"] = self.tray.isChecked()
        c["notifications"] = self.notifications.isChecked()
        core.save_config(c)
        if changed:
            self.w.restart()
        else:
            info(self, _("Saved."))

    def save_notifications(self, on: bool):
        c = core.load_config()
        c["notifications"] = on
        core.save_config(c)
        self.w.config["notifications"] = on

    def refresh(self, state):
        for field in self.fields:
            field.setEnabled(not state)
        self.locked_note.setVisible(bool(state))


# ======================================================================
# Window
# ======================================================================

class Window(QWidget):
    def __init__(self, server: QLocalServer | None = None):
        super().__init__()
        self.server = server
        self.config = core.load_config()
        self.setWindowTitle("Pestillo")
        self.setWindowIcon(QIcon(str(core.ICON)))
        self.resize(560, 580)

        self.tabs = QTabWidget()
        self.block = BlockTab(self)
        self.lists = ListsTab(self)
        self.schedules = SchedulesTab(self)
        self.stats = StatsTab()
        self.settings = SettingsTab(self)
        self.tabs.addTab(self.block, theme_icon("media-playback-start"), _("Block"))
        self.tabs.addTab(self.lists, theme_icon("view-list-details"), _("Lists"))
        self.tabs.addTab(self.schedules, theme_icon("view-calendar"), _("Schedules"))
        self.tabs.addTab(self.stats, theme_icon("view-statistics"), _("Stats"))
        self.tabs.addTab(self.settings, theme_icon("configure"), _("Settings"))
        self.tabs.currentChanged.connect(lambda _i: self.refresh())
        QVBoxLayout(self).addWidget(self.tabs)

        if self.config["schedules"]:
            core.ensure_daemon()  # schedules need the background process
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(1000)
        self.refresh()

    def lists_changed(self):
        self.block.reload_lists()
        self.schedules.reload()

    def refresh(self):
        state = core.load_state()
        if state and not core.daemon_running():
            core.ensure_daemon()
        self.block.refresh(state)
        self.settings.refresh(state)
        if self.tabs.currentWidget() is self.stats:
            self.stats.refresh()

    def restart(self):
        """Reopen the window (used after changing the language)."""
        if self.server:
            self.server.close()
        subprocess.Popen([sys.executable, "-m", "pestillo"], start_new_session=True)
        QApplication.quit()


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Pestillo")
    app.setApplicationVersion(__version__)
    app.setDesktopFileName("pestillo")
    app.setWindowIcon(QIcon(str(core.ICON)))
    if i18n.is_rtl():
        app.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

    # Single window: if one is already open, ask it to come to the front and exit.
    socket = QLocalSocket()
    socket.connectToServer(INSTANCE)
    if socket.waitForConnected(300):
        socket.write(b"show")
        socket.waitForBytesWritten(300)
        return 0

    server = QLocalServer()
    QLocalServer.removeServer(INSTANCE)
    server.listen(INSTANCE)
    window = Window(server)

    def bring_to_front():
        server.nextPendingConnection()
        window.showNormal()
        window.raise_()
        window.activateWindow()

    server.newConnection.connect(bring_to_front)
    window.show()
    return app.exec()
