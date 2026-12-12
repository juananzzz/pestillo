"""Command line. With no arguments it opens the window."""
from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime

from . import __version__, core, i18n
from .i18n import _


def _pick_list(config: dict, name: str | None) -> dict:
    if not name:
        return core.find_list(config, config["last"]["list"]) or config["lists"][0]
    wanted = name.lower()
    for lst in config["lists"]:
        if lst["name"].lower().startswith(wanted):
            return lst
    sys.exit(_("There is no list called “{name}”. See them with “pestillo lists”.", name=name))


def _status() -> None:
    state = core.load_state()
    if state:
        phase = core.current_phase(state)
        left = core.fmt_clock(phase["end"] - time.time())
        if phase["kind"] == "break":
            print(_("Break: {time} left", time=left))
        elif phase["rounds"] > 1:
            print(_("Round {n}/{total}: {time} left", n=phase["round"],
                    total=phase["rounds"], time=left))
        else:
            print(_("Blocking: {time} left", time=left))
        print(_("Ends at {end}", end=f"{datetime.fromtimestamp(state['end']):%H:%M}") + ". "
              + _("Blocked: {apps}", apps=", ".join(a["name"] for a in state["apps"]))
              + (f" ({_('strict')})" if state.get("strict") else ""))
    else:
        print(_("Not blocking."))
    print(_("Today: {time}", time=core.fmt_minutes(core.minutes_today())) + " · "
          + _("Streak (days)") + f": {core.streak()}")


def main(argv: list[str] | None = None) -> int:
    i18n.set_language(core.configured_language())

    p = argparse.ArgumentParser(prog="pestillo",
                                description=_("Block the apps you choose, for as long as you choose."))
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command")

    s = sub.add_parser("start", help=_("start a block"))
    s.add_argument("minutes", type=float, nargs="?",
                   help=_("duration (in pomodoro, minutes of each blocking round)"))
    s.add_argument("-l", "--list", help=_("which list to block (default: the last one)"))
    s.add_argument("-p", "--pomodoro", metavar="ROUNDS", type=int,
                   help=_("pomodoro with this many rounds"))
    s.add_argument("-b", "--break", dest="rest", type=float,
                   help=_("break minutes (pomodoro)"))
    s.add_argument("-s", "--strict", action="store_true", help=_("can't be stopped"))

    sub.add_parser("status", help=_("show whether a block is running and how long is left"))
    e = sub.add_parser("extend", help=_("add minutes to the running phase"))
    e.add_argument("minutes", type=float, nargs="?")
    sub.add_parser("stop", help=_("stop the block (asks twice)"))
    sub.add_parser("lists", help=_("show the lists and their apps"))
    sub.add_parser("schedules", help=_("show the schedules"))
    sub.add_parser("stats", help=_("minutes blocked in the last 7 days"))
    sub.add_parser("daemon", help=argparse.SUPPRESS)
    args = p.parse_args(argv)

    if args.command is None:
        from .ui import main as window
        return window()
    if args.command == "daemon":
        from .daemon import main as daemon
        return daemon()

    config = core.load_config()
    if args.command == "start":
        if core.load_state():
            sys.exit(_("A block is already running. Use “pestillo extend”."))
        lst = _pick_list(config, args.list)
        if not lst["apps"]:
            sys.exit(_("The list “{name}” is empty.", name=lst["name"]))
        if args.pomodoro:
            pc = config["pomodoro"]
            work = args.minutes or pc["work"]
            rest = args.rest or pc["break"]
            core.start_pomodoro(work, rest, args.pomodoro, lst["apps"], lst["name"], args.strict)
            print(_("Pomodoro: {n} × {work} min with {rest} min breaks.",
                    n=args.pomodoro, work=f"{work:g}", rest=f"{rest:g}"))
        else:
            minutes = args.minutes or config["last"]["minutes"]
            core.start_timer(minutes, lst["apps"], lst["name"], args.strict)
            print(_("Blocking “{name}” for {m} min.", name=lst["name"], m=f"{minutes:g}"))
        core.ensure_daemon()
    elif args.command == "status":
        _status()
    elif args.command == "extend":
        minutes = args.minutes or config["extend_minutes"]
        if not core.extend(minutes):
            sys.exit(_("No block is running."))
        print(_("Added {m} min.", m=f"{minutes:g}"))
    elif args.command == "stop":
        state = core.load_state()
        if not state:
            sys.exit(_("No block is running."))
        if not core.can_stop(state):
            sys.exit(_("Strict mode: can't be stopped."))
        yes = _("y")
        left = core.fmt_clock(state["end"] - time.time())
        for question in (_("Are you sure you want to stop? {time} left.", time=left),
                         _("Really? It will be recorded as stopped.")):
            if input(f"{question} [{yes}/N] ").strip().lower() not in (yes.lower(), "y"):
                sys.exit(_("Keep going."))
        core.finish(completed=False)
        print(_("Block stopped."))
    elif args.command == "lists":
        for lst in config["lists"]:
            print(f"{lst['name']}:")
            for app in lst["apps"]:
                origin = app.get("flatpak") or ", ".join(app.get("processes", []))
                print(f"  - {app['name']}  ({origin})")
    elif args.command == "schedules":
        if not config["schedules"]:
            print(_("No schedules."))
        for s in config["schedules"]:
            off = "" if s.get("enabled", True) else f"  ({_('disabled')})"
            print(f"{s['name']}: {core.schedule_label(s)} [{s['list']}]{off}")
    elif args.command == "stats":
        names = core.day_names()
        for d, m in core.minutes_per_day(7):
            print(f"{names[d.weekday()]} {d:%m-%d}  {'█' * (m // 10):<30} {core.fmt_minutes(m)}")
        print(_("Streak (days)") + f": {core.streak()}")
    return 0
