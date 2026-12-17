"""Core logic, no UI: config, lists, blocks, pomodoro, schedules, history, closing apps."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import psutil

from . import presets
from .i18n import _

APP_ID = "pestillo"


def _xdg(var: str, default: str) -> Path:
    return Path(os.environ.get(var) or Path.home() / default) / APP_ID


CONFIG_DIR = _xdg("XDG_CONFIG_HOME", ".config")
STATE_DIR = _xdg("XDG_STATE_HOME", ".local/state")
DATA_DIR = _xdg("XDG_DATA_HOME", ".local/share")

CONFIG = CONFIG_DIR / "config.json"
STATE = STATE_DIR / "state.json"
SKIPPED = STATE_DIR / "skipped_schedules.json"
PIDFILE = STATE_DIR / "daemon.pid"
HISTORY = DATA_DIR / "history.jsonl"

ICON_DIR = Path(__file__).resolve().parent / "icons"
ICON = ICON_DIR / "pestillo.svg"
ICON_IDLE = ICON_DIR / "pestillo-idle.svg"
ICON_BREAK = ICON_DIR / "pestillo-break.svg"

SERVICE = "pestillo.service"


def day_names() -> list[str]:
    return [_("Mon"), _("Tue"), _("Wed"), _("Thu"), _("Fri"), _("Sat"), _("Sun")]


def default_config() -> dict:
    lists = presets.all_lists()
    return {
        "lists": lists,
        "schedules": [],
        "extend_minutes": 15,
        "tray_always": True,
        "notifications": True,
        "language": "auto",
        "pomodoro": {"work": 50, "break": 10, "rounds": 4},
        "last": {"list": lists[-1]["name"], "mode": "timer", "minutes": 50, "strict": False},
    }


# ---------- small helpers ----------

def write_json(path: Path, data) -> None:
    """Atomic write: the file is either fully replaced or left untouched."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def read_jsonl(path: Path) -> list[dict]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def append_jsonl(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(data, ensure_ascii=False) + "\n")


def fmt_clock(seconds: float) -> str:
    seconds = max(0, int(seconds))
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def fmt_minutes(minutes: int) -> str:
    if minutes >= 60:
        return _("{h} h {m} min", h=minutes // 60, m=f"{minutes % 60:02d}")
    return _("{m} min", m=minutes)


NOTIFY_MS = 6000  # notifications go away on their own after this


def notifications_on() -> bool:
    data = read_json(CONFIG)
    return data.get("notifications", True) if isinstance(data, dict) else True


def notify(title: str, body: str, sound: str | None = None) -> None:
    """Short-lived desktop notification (and optional sound), unless turned off in Settings."""
    if not notifications_on():
        return
    if shutil.which("notify-send"):
        try:
            # Normal urgency + timeout + transient: it disappears by itself and
            # doesn't pile up in the notification history.
            subprocess.run(["notify-send", "-a", "Pestillo", "-i", str(ICON), "-u", "normal",
                            "-t", str(NOTIFY_MS), "-h", "int:transient:1", title, body],
                           timeout=5, capture_output=True)
        except (OSError, subprocess.SubprocessError):
            pass
    if sound and shutil.which("canberra-gtk-play"):
        subprocess.Popen(["canberra-gtk-play", "-i", sound],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ---------- config ----------

def configured_language() -> str:
    data = read_json(CONFIG)
    return data.get("language", "auto") if isinstance(data, dict) else "auto"


def load_config() -> dict:
    data = read_json(CONFIG)
    if not isinstance(data, dict):
        data = default_config()
        write_json(CONFIG, data)
    defaults = default_config()
    for key, value in defaults.items():
        data.setdefault(key, value)
    for key, value in defaults["last"].items():
        data["last"].setdefault(key, value)
    for lst in data["lists"]:
        for app in lst.get("apps", []):
            app.setdefault("processes", [])
            app.setdefault("icon", app.get("flatpak") or next(iter(app["processes"]), ""))
    return data


def save_config(data: dict) -> None:
    write_json(CONFIG, data)


def find_list(config: dict, name: str) -> dict | None:
    return next((l for l in config["lists"] if l["name"] == name), None)


def add_preset(config: dict, key: str) -> dict:
    """Add a ready-made list. If one with that name exists, add only the missing apps."""
    new = presets.preset(key)
    existing = find_list(config, new["name"])
    if not existing:
        config["lists"].append(new)
        return new
    have = {a["name"] for a in existing["apps"]}
    existing["apps"] += [a for a in new["apps"] if a["name"] not in have]
    return existing


_installed_flatpaks: set[str] | None = None


def is_installed(app: dict) -> bool:
    global _installed_flatpaks
    if _installed_flatpaks is None:
        _installed_flatpaks = set()
        if shutil.which("flatpak"):
            try:
                out = subprocess.run(["flatpak", "list", "--app", "--columns=application"],
                                     capture_output=True, text=True, timeout=10).stdout
                _installed_flatpaks = set(out.split())
            except (OSError, subprocess.SubprocessError):
                pass
    if app.get("flatpak") in _installed_flatpaks:
        return True
    return any(shutil.which(p) for p in app.get("processes", []))


# ---------- blocks ----------

def _new_state(apps, list_name, strict, source, phases) -> dict:
    return {"start": phases[0]["start"], "end": phases[-1]["end"], "apps": apps,
            "list": list_name, "strict": strict, "source": source, "phases": phases}


def start_timer(minutes: float, apps: list[dict], list_name: str = "", strict: bool = False,
                source: str = "manual", now: float | None = None) -> dict:
    now = time.time() if now is None else now
    phases = [{"kind": "block", "start": now, "end": now + minutes * 60}]
    state = _new_state(apps, list_name, strict, source, phases)
    write_json(STATE, state)
    return state


def start_pomodoro(work: float, rest: float, rounds: int, apps: list[dict],
                   list_name: str = "", strict: bool = False, now: float | None = None) -> dict:
    t = time.time() if now is None else now
    phases = []
    for i in range(rounds):
        phases.append({"kind": "block", "start": t, "end": t + work * 60})
        t += work * 60
        if i < rounds - 1:  # no break after the last round
            phases.append({"kind": "break", "start": t, "end": t + rest * 60})
            t += rest * 60
    state = _new_state(apps, list_name, strict, "manual", phases)
    write_json(STATE, state)
    return state


def phases(state: dict) -> list[dict]:
    return state.get("phases") or [{"kind": "block", "start": state.get("start", 0),
                                    "end": state["end"]}]


def current_phase(state: dict, now: float | None = None) -> dict:
    """The running phase, plus its round number and the total number of rounds."""
    now = time.time() if now is None else now
    all_phases = phases(state)
    rounds = sum(1 for p in all_phases if p["kind"] == "block")
    rnd = 0
    for p in all_phases:
        if p["kind"] == "block":
            rnd += 1
        if now < p["end"]:
            return {**p, "round": rnd, "rounds": rounds}
    return {**all_phases[-1], "round": rounds, "rounds": rounds}


def is_blocking(state: dict | None, now: float | None = None) -> bool:
    return bool(state) and current_phase(state, now)["kind"] == "block"


def load_state() -> dict | None:
    """The running block, or None if there is none or it has ended."""
    state = read_json(STATE)
    if not isinstance(state, dict) or state.get("end", 0) <= time.time():
        return None
    return state


def block_expired() -> bool:
    """There is a state file, but its time is up."""
    state = read_json(STATE)
    return isinstance(state, dict) and state.get("end", 0) <= time.time()


def extend(minutes: float) -> dict | None:
    """Lengthen the running phase (and push the following ones)."""
    state = load_state()
    if not state:
        return None
    now, extra = time.time(), minutes * 60
    all_phases = phases(state)
    push = False
    for p in all_phases:
        if push:
            p["start"] += extra
            p["end"] += extra
        elif now < p["end"]:
            p["end"] += extra
            push = True
    state["phases"] = all_phases
    state["end"] = all_phases[-1]["end"]
    write_json(STATE, state)
    return state


def block_spans(state: dict, until: float) -> list[list[float]]:
    """Blocking intervals (breaks excluded) that have already happened."""
    return [[p["start"], min(p["end"], until)] for p in phases(state)
            if p["kind"] == "block" and p["start"] < until]


def finish(completed: bool) -> None:
    """End the block and record it in the history."""
    state = read_json(STATE)
    if isinstance(state, dict) and state.get("end"):
        end = min(state["end"], time.time())
        append_jsonl(HISTORY, {
            "start": state.get("start", end), "end": end, "completed": completed,
            "list": state.get("list", ""), "spans": block_spans(state, end)})
        source = state.get("source", "")
        if not completed and source.startswith("schedule:"):
            skip_schedule(source.split(":", 1)[1])
    STATE.unlink(missing_ok=True)


def can_stop(state: dict | None) -> bool:
    return bool(state) and not state.get("strict")


# ---------- schedules ----------

def _hhmm(text: str) -> int:
    h, m = text.split(":")
    return int(h) * 60 + int(m)


def skip_schedule(name: str, day: date | None = None) -> None:
    skipped = read_json(SKIPPED) or {}
    skipped[name] = (day or date.today()).isoformat()
    write_json(SKIPPED, skipped)


def active_schedule(config: dict, now: datetime | None = None) -> tuple[dict, float] | None:
    """The schedule that applies right now (and when it ends), if any."""
    now = now or datetime.now()
    skipped = read_json(SKIPPED) or {}
    minute = now.hour * 60 + now.minute
    for s in config.get("schedules", []):
        if not s.get("enabled", True) or now.weekday() not in s.get("days", []):
            continue
        if skipped.get(s["name"]) == now.date().isoformat():
            continue
        try:
            start, end = _hhmm(s["start"]), _hhmm(s["end"])
        except (KeyError, ValueError):
            continue
        if start <= minute < end:
            ends = now.replace(hour=end // 60, minute=end % 60, second=0, microsecond=0)
            return s, ends.timestamp()
    return None


def start_schedule(config: dict, schedule: dict, end: float) -> dict | None:
    lst = find_list(config, schedule.get("list", ""))
    if not lst or not lst["apps"]:
        return None
    now = time.time()
    return start_timer((end - now) / 60, lst["apps"], lst["name"],
                       bool(schedule.get("strict")), f"schedule:{schedule['name']}", now)


def schedule_label(s: dict) -> str:
    names = day_names()
    days = " ".join(names[d] for d in sorted(s.get("days", [])))
    return f"{days}  {s.get('start', '?')}–{s.get('end', '?')}"


# ---------- history & stats ----------

def _all_spans() -> list[list[float]]:
    spans = []
    for e in read_jsonl(HISTORY):
        if "spans" in e:
            spans += e["spans"]
        elif "start" in e and "end" in e:
            spans.append([e["start"], e["end"]])
    state = load_state()
    if state:
        spans += block_spans(state, time.time())
    return spans


def minutes_per_day(days: int = 14, today: date | None = None) -> list[tuple[date, int]]:
    today = today or date.today()
    first = today - timedelta(days=days - 1)
    totals = {first + timedelta(days=i): 0.0 for i in range(days)}
    for a, b in _all_spans():
        d = datetime.fromtimestamp(a).date()
        while a < b:
            day_end = datetime.combine(d + timedelta(days=1), datetime.min.time()).timestamp()
            cut = min(b, day_end)
            if d in totals:
                totals[d] += cut - a
            a, d = cut, d + timedelta(days=1)
    return [(d, int(s // 60)) for d, s in totals.items()]


def minutes_today() -> int:
    return minutes_per_day(1)[0][1]


def streak(today: date | None = None) -> int:
    """Consecutive days (up to today or yesterday) with some blocked time."""
    today = today or date.today()
    n = 0
    for i, (_d, m) in enumerate(reversed(minutes_per_day(365, today))):
        if m > 0:
            n += 1
        elif i == 0:  # nothing yet today doesn't break the streak
            continue
        else:
            break
    return n


def recent_sessions(n: int = 10) -> list[dict]:
    return list(reversed(read_jsonl(HISTORY)))[:n]


# ---------- background daemon ----------

def daemon_running() -> bool:
    try:
        p = psutil.Process(int(PIDFILE.read_text()))
        return "daemon" in p.cmdline()
    except (OSError, ValueError, psutil.Error):
        return False


def service_installed() -> bool:
    if not shutil.which("systemctl"):
        return False
    r = subprocess.run(["systemctl", "--user", "cat", SERVICE], capture_output=True)
    return r.returncode == 0


def ensure_daemon() -> None:
    """Make sure the background process is running."""
    if daemon_running():
        return
    if service_installed():
        subprocess.run(["systemctl", "--user", "start", SERVICE], capture_output=True)
        return
    subprocess.Popen([sys.executable, "-m", "pestillo", "daemon"],
                     start_new_session=True, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ---------- closing apps ----------

def running_flatpaks() -> set[str]:
    if not shutil.which("flatpak"):
        return set()
    try:
        out = subprocess.run(["flatpak", "ps", "--columns=application"],
                             capture_output=True, text=True, timeout=5).stdout
        return set(out.split())
    except (OSError, subprocess.SubprocessError):
        return set()


def _protected() -> set[int]:
    """This process and its parents are never closed."""
    me = psutil.Process()
    return {me.pid, *(p.pid for p in me.parents())}


def processes_of(app: dict) -> list[psutil.Process]:
    names = set(app.get("processes", []))
    if not names:
        return []
    protected = _protected()
    found = []
    for p in psutil.process_iter(["name", "exe"]):
        if p.pid in protected:
            continue
        exe = os.path.basename(p.info["exe"] or "")
        if p.info["name"] in names or exe in names:
            found.append(p)
    return found


def close_apps(apps: list[dict]) -> list[str]:
    """Close whichever of these apps are open. Returns the names of the ones closed."""
    closed = []
    flatpaks = running_flatpaks()
    to_kill: list[psutil.Process] = []
    for app in apps:
        hit = False
        fp = app.get("flatpak")
        if fp and fp in flatpaks:
            subprocess.run(["flatpak", "kill", fp], capture_output=True, timeout=10)
            hit = True
        procs = processes_of(app)
        if procs:
            to_kill += procs
            hit = True
        if hit:
            closed.append(app["name"])
    # Ask nicely first; kill whatever ignores it.
    for p in to_kill:
        try:
            p.terminate()
        except psutil.Error:
            pass
    _gone, alive = psutil.wait_procs(to_kill, timeout=1.5)
    for p in alive:
        try:
            p.kill()
        except psutil.Error:
            pass
    return closed
