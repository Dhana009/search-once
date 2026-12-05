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
    """Today's runs, their states and tokens, and the front doors."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.base = pathlib.Path(self.folder.name) / "research"
        own = pathlib.Path(self.folder.name) / "own.json"
        own.write_text(json.dumps({"research_root": str(self.base), "daily_cap_tokens": 2000000,
                                   "hub": {"runs": 2, "front_doors": 1}}))
        os.environ[settings.USER_ENV] = str(own)

    def tearDown(self):
        os.environ.pop(settings.USER_ENV, None)
        self.folder.cleanup()

    def log(self, topic: str, run: str, text: str) -> pathlib.Path:
        folder = self.base / topic / "notes" / run
        folder.mkdir(parents=True)
        (folder / "run-log.md").write_text(text, encoding="utf-8")
        return folder

    def test_today_lists_only_todays_runs_newest_first_with_their_state(self):
        # Guards: a tab that shows yesterday's runs as today's, or a stopped run as done.
        self.log("a", "r-1", run_log("2026-12-05T09:00:00", 100, "done · ok"))
        self.log("a", "r-2", run_log("2026-12-05T11:00:00", 200, "stopped · cap"))
        self.log("b", "r-3", run_log("2026-12-04T23:00:00", 999, "done · ok"))
        today = hub_view.view(DAY)["today"]
        self.assertEqual(today["runs"], [{"topic": "a", "run": "r-2", "state": "stopped", "tokens": 200},
                                         {"topic": "a", "run": "r-1", "state": "done", "tokens": 100}])
        self.assertEqual(today["tokens"], 300)  # the daily cap's own count (runlog.today_sum)
        self.assertEqual(today["cap"], 2000000)

    def test_a_run_still_going_says_so_and_the_list_is_cut_to_the_setting(self):
        # Guards: a run in progress shown as finished; a tab that grows past its setting.
        for hour in (8, 9, 10):
            self.log("a", f"r-{hour}", run_log(f"2026-12-05T{hour:02d}:00:00", 10))
        runs = hub_view.view(DAY)["today"]["runs"]
        self.assertEqual([run["run"] for run in runs], ["r-10", "r-9"])
        self.assertEqual({run["state"] for run in runs}, {"going"})

    def test_front_doors_are_the_runs_index_files_newest_first(self):
        # Guards: a tab whose front-door links lead nowhere.
        older = self.log("a", "r-1", run_log("2026-12-05T09:00:00", 1, "done · ok"))
        newer = self.log("b", "r-2", run_log("2026-12-05T10:00:00", 1, "done · ok"))
        (older / "index.md").write_text("old")
        (newer / "index.md").write_text("new")
        os.utime(older / "index.md", (1, 1))
        doors = hub_view.view(DAY)["front_doors"]
        self.assertEqual(doors, [{"topic": "b", "run": "r-2", "path": (newer / "index.md").resolve().as_posix()}])

    def test_no_research_folder_yet_gives_an_empty_view(self):
        # Guards: a tab that breaks for a new user before their first run.
        view = hub_view.view(DAY)
        self.assertEqual((view["today"]["runs"], view["today"]["tokens"], view["front_doors"]), ([], 0, []))


if __name__ == "__main__":
    unittest.main()
