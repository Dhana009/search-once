"""Tests for scripts/hub_view.py: what search-once's tab in plugboard's panel shows.

Each test names the harm it guards against.
"""

import datetime
import json
import os
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import hub_view  # noqa: E402
import settings  # noqa: E402

DAY = datetime.date(2026, 12, 5)


def run_log(started: str, tokens: int, end: str = "") -> str:
    """A run log as runlog.py writes it."""
    lines = ["# Run log", "", f"started: {started}", "ceiling: 1000000", "", "## Steps", "",
             f"- tokens +{tokens} (step 4)"]
    return "\n".join(lines + ([f"tokens used: {tokens}", f"end: {end}"] if end else [])) + "\n"


class HubViewTest(unittest.TestCase):
    """The day's tokens and runs, the latest run, the recent topics."""

    def setUp(self):
        # ISOLATE_HOME: the person's own Home switches (home.json in the plugin's data folder) never reach a test.
        self.home = tempfile.TemporaryDirectory()
        os.environ["CLAUDE_PLUGIN_DATA"] = self.home.name
        self.folder = tempfile.TemporaryDirectory()
        self.base = pathlib.Path(self.folder.name) / "research"
        own = pathlib.Path(self.folder.name) / "own.json"
        own.write_text(json.dumps({"research_root": str(self.base), "daily_cap_tokens": 2000000,
                                   "hub": {"topics": 2}}))
        os.environ[settings.USER_ENV] = str(own)

    def tearDown(self):
        os.environ.pop("CLAUDE_PLUGIN_DATA", None)
        self.home.cleanup()
        os.environ.pop(settings.USER_ENV, None)
        self.folder.cleanup()

    def log(self, topic: str, run: str, text: str) -> pathlib.Path:
        folder = self.base / topic / "notes" / run
        folder.mkdir(parents=True)
        (folder / "run-log.md").write_text(text, encoding="utf-8")
        return folder

    def test_today_counts_only_todays_runs_and_the_latest_is_the_newest_with_its_state(self):
        # Guards: yesterday's runs counted as today's, or a stopped run shown as done.
        self.log("a", "tools-20261205-090000", run_log("2026-12-05T09:00:00", 100, "done · ok"))
        self.log("a", "tools-20261205-110000", run_log("2026-12-05T11:00:00", 200, "stopped · cap"))
        self.log("b", "old-20261204-230000", run_log("2026-12-04T23:00:00", 999, "done · ok"))
        view = hub_view.view(DAY)
        self.assertEqual(view["today"], {"tokens": 300, "cap": 2000000, "runs": 2})  # runlog.today_sum's own count
        self.assertEqual(view["latest"], {"topic": "a", "report": "tools", "state": "stopped",
                                          "started": "2026-12-05T11:00:00", "tokens": 200})

    def test_a_run_still_going_says_so(self):
        # Guards: a run in progress shown as finished.
        self.log("a", "r-20261205-080000", run_log("2026-12-05T08:00:00", 10))
        self.assertEqual(hub_view.view(DAY)["latest"]["state"], "going")

    def test_topics_are_names_each_once_newest_first_cut_to_the_setting(self):
        # Guards: a tab cluttered with file paths or the same topic again and again (decision 0018).
        for topic, run, when in (("a", "r1", 1), ("a", "r2", 2), ("b", "r3", 3), ("c", "r4", 0)):
            folder = self.log(topic, run, run_log("2026-12-05T08:00:00", 1, "done · ok"))
            (folder / "index.md").write_text("front door")
            os.utime(folder / "index.md", (when * 1000, when * 1000))
        self.assertEqual(hub_view.view(DAY)["topics"], ["b", "a"])

    def test_no_research_yet_gives_an_empty_view(self):
        # Guards: a tab that breaks for a new user before their first run.
        view = hub_view.view(DAY)
        self.assertEqual((view["today"]["runs"], view["latest"], view["topics"]), (0, None, []))


if __name__ == "__main__":
    unittest.main()
