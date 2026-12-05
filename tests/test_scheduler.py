"""Tests for scripts/due.py, scripts/scheduler.py and automate.py tick: the schedule, on every system.

The scheduler entries are written into a temporary home folder and the system commands (launchctl, schtasks,
systemctl, crontab) are a stand-in that records them: no test installs a real schedule. Each test names its harm.
"""

import datetime
import json
import os
import pathlib
import plistlib
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
import xml.etree.ElementTree as ElementTree

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import automate  # noqa: E402
import due  # noqa: E402
import scheduler  # noqa: E402
import settings  # noqa: E402
import store  # noqa: E402

TWICE = [{"hour": 10, "minute": 0, "days": []}, {"hour": 18, "minute": 0, "days": []}]
D = datetime.datetime


class DueTest(unittest.TestCase):
    """A missed time runs once; nothing runs twice for one time."""

    def test_a_time_passed_since_the_last_run_is_due(self):
        # Guards: the 10:00 briefing never coming because tick ran at 10:12.
        self.assertEqual(due.due(TWICE, D(2026, 12, 6, 9, 0), D(2026, 12, 6, 10, 12)), D(2026, 12, 6, 10, 0))
        self.assertIsNone(due.due(TWICE, D(2026, 12, 6, 10, 12), D(2026, 12, 6, 10, 42)))  # already ran for it

    def test_missed_times_run_once(self):
        # Guards: a computer off for two days firing four briefings at once when it wakes.
        self.assertEqual(due.due(TWICE, D(2026, 12, 4, 10, 5), D(2026, 12, 6, 8, 0)), D(2026, 12, 5, 18, 0))

    def test_days_limit_a_time(self):
        # Guards: a Monday-only automation running every day.
        monday = [{"hour": 9, "minute": 0, "days": ["mon"]}]
        self.assertIsNone(due.due(monday, D(2026, 12, 6, 8, 0), D(2026, 12, 6, 10, 0)))  # a Sunday
        self.assertEqual(due.due(monday, D(2026, 12, 6, 8, 0), D(2026, 12, 7, 10, 0)), D(2026, 12, 7, 9, 0))
        self.assertEqual(due.next_time(monday, D(2026, 12, 6, 8, 0)), D(2026, 12, 7, 9, 0))


class FakeSystem:
    """Records system commands; answers as a system where every command works, crontab included."""

    def __init__(self, systemd=True):
        self.calls, self.cron, self.systemd = [], "", systemd

    def __call__(self, command, **options):
        self.calls.append(command)
        if command[:2] == ["crontab", "-"]:
            self.cron = options.get("input", "")
        if command[:2] == ["crontab", "-l"]:
            return subprocess.CompletedProcess(command, 0, self.cron, "")
        if command[:3] == ["systemctl", "--user", "show-environment"] and not self.systemd:
            return subprocess.CompletedProcess(command, 1, "", "no user bus")
        return subprocess.CompletedProcess(command, 0, "", "")


class SchedulerTest(unittest.TestCase):
    """Each system's entry runs tick through the launcher, with catch-up switched on."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = pathlib.Path(self.tmp.name) / "home"
        self.data = pathlib.Path(self.tmp.name) / "data"
        os.environ["CLAUDE_PLUGIN_DATA"] = str(self.data)

    def tearDown(self):
        os.environ.pop("CLAUDE_PLUGIN_DATA", None)
        self.tmp.cleanup()

    def make(self, kind, **options):
        system = FakeSystem(**options)
        with unittest.mock.patch.object(scheduler.shutil, "which", return_value="/bin/systemctl"):
            one = scheduler.Scheduler(kind, self.home, self.data, system)
            return one, system, one.install()

    def test_mac_launchd_agent(self):
        # Guards: a Mac entry that runs once and never again, or not at login.
        one, system, _ = self.make("mac")
        entry = plistlib.loads((self.home / "Library/LaunchAgents/com.search-once.tick.plist").read_bytes())
        self.assertEqual(entry["StartInterval"], 1800)
        self.assertTrue(entry["RunAtLoad"])
        self.assertEqual(entry["ProgramArguments"][1], str(self.data / "tick.py"))
        self.assertEqual(system.calls[1][:2], ["launchctl", "bootstrap"])
        one.remove()
        self.assertFalse((self.home / "Library/LaunchAgents/com.search-once.tick.plist").exists())

    def test_windows_task_catches_up(self):
        # Guards: a Windows task that skips a start missed while the computer slept, or opens a window each time.
        (self.data / "venv/Scripts").mkdir(parents=True)
        (self.data / "venv/Scripts/pythonw.exe").write_text("")
        _, system, _ = self.make("windows")
        xml = (self.data / "search-once-tick.xml").read_text(encoding="utf-16")
        ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
        root = ElementTree.fromstring(xml.encode("utf-16"))
        self.assertEqual(root.find(".//t:StartWhenAvailable", ns).text, "true")
        self.assertEqual(root.find(".//t:Interval", ns).text, "PT30M")
        self.assertIsNotNone(root.find(".//t:LogonTrigger", ns))
        self.assertTrue(root.find(".//t:Command", ns).text.endswith("pythonw.exe"))
        self.assertEqual(system.calls[-1][:3], ["schtasks", "/Create", "/TN"])

    def test_linux_systemd_timer_is_persistent(self):
        # Guards: a Linux timer that forgets a time missed while the computer was off.
        _, system, what = self.make("linux")
        timer = (self.home / ".config/systemd/user/search-once-tick.timer").read_text(encoding="utf-8")
        self.assertIn("Persistent=true", timer)
        self.assertIn("OnCalendar=*:0/30", timer)
        self.assertIn(["systemctl", "--user", "enable", "--now", "search-once-tick.timer"], system.calls)
        self.assertIn("systemd", what)

    def test_linux_without_systemd_uses_cron_and_keeps_other_lines(self):
        # Guards: the person's own crontab lines lost when the entry is installed or removed.
        system = FakeSystem(systemd=False)
        system.cron = "0 1 * * * backup\n"
        one = scheduler.Scheduler("linux", self.home, self.data, system)
        one.install()
        self.assertIn("backup", system.cron)
        self.assertIn("*/30 * * * *", system.cron)
        self.assertIn("@reboot", system.cron)
        self.assertEqual(one.status(), "installed: crontab lines")
        one.remove()
        self.assertEqual(system.cron, "0 1 * * * backup\n")

    def test_launcher_runs_this_plugins_tick_with_the_login(self):
        # Guards: a scheduled run with no PATH to claude, another login, or an old version's folder.
        os.environ["CLAUDE_CONFIG_DIR"] = "/some/profile"
        try:
            path = scheduler.write_launcher(self.data)
        finally:
            os.environ.pop("CLAUDE_CONFIG_DIR")
        text = path.read_text(encoding="utf-8")
        self.assertIn("/some/profile", text)
        self.assertEqual((self.data / "plugin-root").read_text(encoding="utf-8").strip(), settings.PLUGIN_ROOT.as_posix())
        compile(text, str(path), "exec")


class TickTest(unittest.TestCase):
    """tick runs what is due, once, one at a time, and never fails."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        here = pathlib.Path(self.tmp.name)
        os.environ["CLAUDE_PLUGIN_DATA"] = str(here / "data")
        own = here / "own.json"
        own.write_text(json.dumps({"research_root": str(here / "r"), "automations": {"folder": str(here / "a")}}))
        os.environ[settings.USER_ENV] = str(own)
        brief = here / "brief.md"
        brief.write_text((settings.PLUGIN_ROOT / "skills/automations/brief-example-ai-briefing.md").read_text(
            encoding="utf-8"), encoding="utf-8")
        with unittest.mock.patch("sys.stdout"):
            automate.add(str(brief))
        self.ran = []
        patcher = unittest.mock.patch.object(automate.automation_run, "start",
                                             side_effect=lambda name, **_: self.ran.append(name) or self.done(name))
        patcher.start()
        self.addCleanup(patcher.stop)

    def done(self, name):
        store.update(name, last_run=self.now.isoformat())
        return 0

    def tearDown(self):
        os.environ.pop("CLAUDE_PLUGIN_DATA", None)
        os.environ.pop(settings.USER_ENV, None)
        self.tmp.cleanup()

    def tick(self, now):
        self.now = now
        return automate.tick(now)

    def test_due_runs_once_and_off_never(self):
        # Guards: a paused automation running, or one time running twice.
        self.assertEqual(self.tick(D(2026, 12, 6, 10, 5)), 0)
        self.assertEqual(self.ran, [])  # off
        store.update("ai-briefing", on=True, switched_on="2026-12-06T09:00:00")
        self.tick(D(2026, 12, 6, 10, 5))
        self.tick(D(2026, 12, 6, 10, 35))
        self.assertEqual(self.ran, ["ai-briefing"])

    def test_a_held_lock_skips_and_a_stale_lock_is_taken(self):
        # Guards: two ticks starting the same run twice; a crashed tick blocking every later one forever.
        store.update("ai-briefing", on=True, switched_on="2026-12-06T09:00:00")
        lock = settings.automations_folder() / automate.LOCK
        lock.write_text("1")
        self.tick(D(2026, 12, 6, 10, 5))
        self.assertEqual(self.ran, [])
        old = lock.stat().st_mtime - 3 * 3600
        os.utime(lock, (old, old))
        self.tick(D(2026, 12, 6, 10, 5))
        self.assertEqual(self.ran, ["ai-briefing"])
        self.assertFalse(lock.exists())

    def test_a_broken_automation_does_not_stop_tick(self):
        # Guards: one bad automation stopping every other one, or failing the scheduler.
        store.update("ai-briefing", on=True, switched_on="2026-12-06T09:00:00")
        bad = settings.automations_folder() / "aaa-broken"  # before the good one
        bad.mkdir()
        (bad / "brief.md").write_text("nonsense", encoding="utf-8")
        (bad / "state.json").write_text('{"on": true, "switched_on": "not a time"}', encoding="utf-8")
        self.assertEqual(self.tick(D(2026, 12, 6, 10, 5)), 0)
        self.assertEqual(self.ran, ["ai-briefing"])
        self.assertIn("error aaa-broken", (settings.automations_folder() / automate.TICK_LOG).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
