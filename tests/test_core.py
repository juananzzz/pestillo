"""Tests with no extra dependencies:  python3 -m unittest discover -s tests"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

_tmp = tempfile.mkdtemp(prefix="pestillo-test-")
for var in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME"):
    os.environ[var] = os.path.join(_tmp, var)

from pestillo import core, i18n, presets  # noqa: E402
from pestillo.apps import parse_desktop  # noqa: E402

i18n.set_language("en")


class Base(unittest.TestCase):
    def setUp(self):
        for var in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_DATA_HOME"):
            shutil.rmtree(os.environ[var], ignore_errors=True)
        i18n.set_language("en")


class TestState(Base):
    def test_no_block(self):
        self.assertIsNone(core.load_state())

    def test_start_and_read(self):
        core.start_timer(10, [{"name": "X", "processes": ["x"]}])
        self.assertAlmostEqual(core.load_state()["end"] - time.time(), 600, delta=2)

    def test_expired(self):
        core.start_timer(-1, [])
        self.assertIsNone(core.load_state())
        self.assertTrue(core.block_expired())

    def test_extend(self):
        core.start_timer(10, [])
        before = core.load_state()["end"]
        core.extend(5)
        self.assertAlmostEqual(core.load_state()["end"] - before, 300, delta=1)

    def test_extend_without_block(self):
        self.assertIsNone(core.extend(5))

    def test_finish_writes_history(self):
        core.start_timer(10, [])
        core.finish(completed=False)
        self.assertIsNone(core.load_state())
        self.assertEqual(len(core.read_jsonl(core.HISTORY)), 1)

    def test_corrupt_state(self):
        core.STATE.parent.mkdir(parents=True, exist_ok=True)
        core.STATE.write_text("{not json")
        self.assertIsNone(core.load_state())

    def test_strict_cannot_stop(self):
        self.assertFalse(core.can_stop(core.start_timer(10, [], strict=True)))
        self.assertTrue(core.can_stop(core.start_timer(10, [])))


class TestPomodoro(Base):
    def test_phases(self):
        t0 = time.time()
        s = core.start_pomodoro(25, 5, 3, [], now=t0)
        self.assertEqual([p["kind"] for p in s["phases"]],
                         ["block", "break", "block", "break", "block"])
        self.assertAlmostEqual(s["end"] - t0, (25 * 3 + 5 * 2) * 60)

    def test_current_phase(self):
        t0 = time.time()
        s = core.start_pomodoro(25, 5, 2, [], now=t0)
        self.assertEqual(core.current_phase(s, t0 + 60)["kind"], "block")
        self.assertEqual(core.current_phase(s, t0 + 26 * 60)["kind"], "break")
        p = core.current_phase(s, t0 + 31 * 60)
        self.assertEqual((p["kind"], p["round"], p["rounds"]), ("block", 2, 2))
        self.assertFalse(core.is_blocking(s, t0 + 26 * 60))

    def test_extend_pushes_later_phases(self):
        s = core.start_pomodoro(25, 5, 2, [])
        end_before = s["end"]
        s = core.extend(10)
        self.assertAlmostEqual(s["end"] - end_before, 600, delta=1)
        self.assertAlmostEqual(s["phases"][1]["start"], s["phases"][0]["end"], delta=0.01)

    def test_history_counts_only_blocking(self):
        t0 = time.time() - 40 * 60  # 25 block + 5 break + 10 block so far
        core.start_pomodoro(25, 5, 2, [], now=t0)
        core.finish(completed=False)
        spans = core.read_jsonl(core.HISTORY)[0]["spans"]
        self.assertAlmostEqual(sum(b - a for a, b in spans) / 60, 35, delta=0.1)


class TestSchedules(Base):
    def config(self, **kw):
        s = {"name": "Morning", "days": [0, 1, 2, 3, 4], "start": "09:00", "end": "13:00",
             "list": "L", "enabled": True, **kw}
        return {"lists": [{"name": "L", "apps": [{"name": "A", "processes": ["a"]}]}],
                "schedules": [s]}

    def test_inside_and_outside(self):
        monday_10 = datetime(2026, 12, 7, 10, 0)
        self.assertIsNotNone(core.active_schedule(self.config(), monday_10))
        self.assertIsNone(core.active_schedule(self.config(), monday_10.replace(hour=14)))
        self.assertIsNone(core.active_schedule(self.config(), datetime(2026, 12, 6, 10)))

    def test_disabled(self):
        self.assertIsNone(core.active_schedule(self.config(enabled=False),
                                               datetime(2026, 12, 7, 10)))

    def test_end_time(self):
        _s, end = core.active_schedule(self.config(), datetime(2026, 12, 7, 10, 30))
        self.assertEqual(datetime.fromtimestamp(end), datetime(2026, 12, 7, 13, 0))

    def test_stopping_skips_the_day(self):
        monday = datetime(2026, 12, 7, 10, 0)
        core.skip_schedule("Morning", monday.date())
        self.assertIsNone(core.active_schedule(self.config(), monday))
        self.assertIsNotNone(core.active_schedule(self.config(), monday + timedelta(days=1)))


class TestStats(Base):
    def session(self, a: datetime, b: datetime):
        core.append_jsonl(core.HISTORY, {"start": a.timestamp(), "end": b.timestamp(),
                                         "spans": [[a.timestamp(), b.timestamp()]]})

    def test_split_at_midnight(self):
        self.session(datetime(2026, 12, 7, 23, 30), datetime(2026, 12, 8, 0, 45))
        days = dict(core.minutes_per_day(3, date(2026, 12, 8)))
        self.assertEqual(days[date(2026, 12, 7)], 30)
        self.assertEqual(days[date(2026, 12, 8)], 45)

    def test_streak(self):
        for d in (5, 6, 7):
            self.session(datetime(2026, 12, d, 10), datetime(2026, 12, d, 11))
        self.assertEqual(core.streak(date(2026, 12, 7)), 3)
        self.assertEqual(core.streak(date(2026, 12, 8)), 3)  # nothing yet today: still 3
        self.assertEqual(core.streak(date(2026, 12, 9)), 0)


class TestConfig(Base):
    def test_defaults(self):
        c = core.load_config()
        self.assertEqual([l["name"] for l in c["lists"]],
                         ["Browsers", "Games", "Messaging", "Everything"])
        everything = core.find_list(c, "Everything")["apps"]
        self.assertEqual(len(everything), len({a["name"] for a in everything}))

    def test_defaults_follow_language(self):
        i18n.set_language("es")
        self.assertEqual(core.load_config()["lists"][0]["name"], "Navegadores")

    def test_add_preset_merges(self):
        c = {"lists": [{"name": "Messaging", "apps": [{"name": "Discord", "processes": ["x"]}]}]}
        core.add_preset(c, "messaging")
        apps = c["lists"][0]["apps"]
        self.assertEqual(len(c["lists"]), 1)
        self.assertEqual([a["name"] for a in apps].count("Discord"), 1)
        self.assertEqual(apps[0]["processes"], ["x"])  # the user's entry is kept

    def test_no_dangerous_processes(self):
        # "dolphin" is KDE's file manager: it must never be in a preset.
        forbidden = {"dolphin", "plasmashell", "kwin_wayland", "systemd", "python3", "sh"}
        for key in presets.KEYS:
            for app in presets.apps_of(key):
                self.assertFalse(forbidden & set(app["processes"]), app["name"])


class TestNotify(Base):
    def calls(self):
        from unittest import mock
        with mock.patch.object(core.subprocess, "run") as run, \
             mock.patch.object(core.shutil, "which", return_value="/usr/bin/notify-send"):
            core.notify("T", "B")
        return run.call_args_list

    def test_expires_on_its_own(self):
        args = self.calls()[0].args[0]
        self.assertIn("-t", args)
        self.assertEqual(args[args.index("-u") + 1], "normal")
        self.assertIn("int:transient:1", args)

    def test_can_be_turned_off(self):
        c = core.load_config()
        c["notifications"] = False
        core.save_config(c)
        self.assertEqual(self.calls(), [])


class TestCloseApps(Base):
    def test_closes_process_by_name(self):
        # Short name (the kernel cuts process names at 15 chars), and argv[0] stays "sleep"
        # so multi-call coreutils builds still know what to run.
        fake = Path(_tmp) / "pestillo-fake"
        shutil.copy(shutil.which("sleep"), fake)
        p = subprocess.Popen(["sleep", "60"], executable=str(fake))
        try:
            time.sleep(0.3)
            closed = core.close_apps([{"name": "Fake", "processes": [fake.name]}])
            self.assertEqual(closed, ["Fake"])
            self.assertIsNotNone(p.wait(timeout=5))
        finally:
            if p.poll() is None:
                p.kill()

    def test_never_closes_itself(self):
        import psutil
        me = psutil.Process().name()
        self.assertNotIn(os.getpid(), [p.pid for p in core.processes_of({"processes": [me]})])

    def test_nothing_to_close(self):
        self.assertEqual(core.close_apps([{"name": "N", "processes": ["no-such-proc-xyz"]}]), [])


class TestDesktopFiles(unittest.TestCase):
    def parse(self, text):
        f = Path(tempfile.mkstemp(suffix=".desktop", dir=_tmp)[1])
        f.write_text(text)
        return parse_desktop(f)

    def test_flatpak(self):
        app = self.parse("[Desktop Entry]\nType=Application\nName=Discord\n"
                         "Exec=/usr/bin/flatpak run com.discordapp.Discord\n"
                         "X-Flatpak=com.discordapp.Discord\n")
        self.assertEqual(app["flatpak"], "com.discordapp.Discord")

    def test_native_with_env(self):
        app = self.parse("[Desktop Entry]\nType=Application\nName=Steam\n"
                         "Exec=env FOO=1 /usr/bin/steam %U\n")
        self.assertEqual(app["processes"], ["steam"])

    def test_hidden(self):
        self.assertIsNone(self.parse(
            "[Desktop Entry]\nType=Application\nName=X\nExec=x\nNoDisplay=true\n"))


class TestI18n(unittest.TestCase):
    def tearDown(self):
        i18n.set_language("en")

    def test_fallback_to_english(self):
        i18n.set_language("xx")
        self.assertEqual(i18n.current(), "en")
        self.assertEqual(i18n._("Block for {m} min", m=5), "Block for 5 min")

    def test_translation(self):
        i18n.set_language("de")
        self.assertEqual(i18n._("Cancel"), "Abbrechen")

    def test_detect(self):
        old = {k: os.environ.get(k) for k in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG")}
        try:
            for k in old:
                os.environ.pop(k, None)
            os.environ["LANG"] = "pt_BR.UTF-8"
            self.assertEqual(i18n.detect(), "pt")
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def test_every_locale_complete_and_placeholders_match(self):
        sys.path.insert(0, str(ROOT / "tools"))
        from extract_strings import strings
        keys = strings()
        ph = re.compile(r"\{(\w+)\}")
        for f in i18n.LOCALE_DIR.glob("*.json"):
            table = json.loads(f.read_text(encoding="utf-8"))
            for k in keys:
                self.assertIn(k, table, f"{f.stem}: {k!r}")
                self.assertEqual(set(ph.findall(k)), set(ph.findall(table[k])), f"{f.stem}: {k!r}")
        self.assertEqual({f.stem for f in i18n.LOCALE_DIR.glob("*.json")} | {"en"},
                         set(i18n.LANGUAGES))


if __name__ == "__main__":
    unittest.main()
