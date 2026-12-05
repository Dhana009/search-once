"""Tests for scripts/run.py: starting a run with no person present (build piece 6).

subprocess.run is replaced by a stand-in that records the command, so no test starts a real session. Each test names the harm it guards.
"""

import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import run  # noqa: E402
import settings  # noqa: E402


class RunTest(unittest.TestCase):
    """The brief gate comes first; the session gets only the allowed tools, on Sonnet."""

    def setUp(self):
        # ISOLATE_HOME: the person's own Home switches (home.json in the plugin's data folder) never reach a test.
        self.home = tempfile.TemporaryDirectory()
        os.environ["CLAUDE_PLUGIN_DATA"] = self.home.name
        self.folder = tempfile.TemporaryDirectory()
        here = pathlib.Path(self.folder.name)
        self.args = here / "args.json"
        research = here / "research"

        def fake_claude(command, **_):
            # Records the command; with FAKE_END, writes a run log as a real run would. The same on every system.
            self.args.write_text(json.dumps(command[1:]), encoding="utf-8")
            end = os.environ.get("FAKE_END")
            if end:
                log = research / "t/notes/r-20261205-1000/run-log.md"
                log.parent.mkdir(parents=True, exist_ok=True)
                log.write_text("started: x\nend: " + end + " · why\n", encoding="utf-8")
            return subprocess.CompletedProcess(command, 0)

        patcher = unittest.mock.patch.object(run.subprocess, "run", side_effect=fake_claude)
        patcher.start()
        self.addCleanup(patcher.stop)
        tools = unittest.mock.patch.object(run, "lacks_tools", return_value=False)
        tools.start()
        self.addCleanup(tools.stop)
        self.own = here / "own.json"
        self.values = {"research_root": str(research), "timer": {"claude_command": "claude"}}
        self.own.write_text(json.dumps(self.values))
        os.environ[settings.USER_ENV] = str(self.own)
        self.brief = here / "brief.md"
        self.brief.write_text((settings.PLUGIN_ROOT / "skills/research/brief-example-good.md").read_text(encoding="utf-8"),
                              encoding="utf-8")

    def tearDown(self):
        os.environ.pop("CLAUDE_PLUGIN_DATA", None)
        self.home.cleanup()
        os.environ.pop(settings.USER_ENV, None)
        self.folder.cleanup()

    def test_a_python_without_the_pdf_reader_starts_nothing(self):
        with unittest.mock.patch.object(run, "lacks_tools", return_value=True):
            self.assertEqual(run.start("t", "r", str(self.brief), "program"), 1)
        self.assertFalse(self.args.exists())

    def test_the_run_uses_the_plugins_own_python_when_its_data_folder_has_one(self):
        venv = pathlib.Path(self.home.name, "venv", "Scripts" if os.name == "nt" else "bin")
        venv.mkdir(parents=True)
        python = venv / ("python.exe" if os.name == "nt" else "python")
        python.write_text("")
        self.assertEqual(run.plugin_python(), python.as_posix())
        self.assertIn(python.as_posix(), run.PROMPT.format(by="x", topic="t", report="r", brief="b", plugin="p",
                                                         python=run.plugin_python()))

    def test_an_unapproved_brief_starts_nothing(self):
        # Guards: a timer researching (and spending on) a brief nobody approved (R2, R3).
        bad = pathlib.Path(self.folder.name) / "bad.md"
        bad.write_text((settings.PLUGIN_ROOT / "skills/research/brief-template.md").read_text())
        self.assertEqual(run.start("t", "r", str(bad)), 1)
        self.assertFalse(self.args.exists())

    def test_success_only_when_the_run_log_says_done(self):
        # Guards: a daily timer run that researched nothing yet reported success, day after day.
        self.assertEqual(run.start("t", "r", str(self.brief)), 3)
        self.assertIn("ended without starting", (pathlib.Path(self.folder.name) / "research/run-log.md").read_text())
        os.environ["FAKE_END"] = "stopped"
        self.assertEqual(run.start("t", "r", str(self.brief)), 3)
        os.environ["FAKE_END"] = "done"
        self.assertEqual(run.start("t", "r", str(self.brief)), 0)
        os.environ.pop("FAKE_END")

    def test_the_session_is_headless_sonnet_with_only_allowed_tools(self):
        # Guards: a timer run that stops to ask, runs on Opus, or can do anything on the machine.
        run.start("t", "r", str(self.brief))
        args = json.loads(self.args.read_text())
        self.assertEqual(args[0], "-p")
        self.assertIn("ask nothing", args[1])
        self.assertEqual(args[args.index("--model") + 1], "sonnet")
        self.assertEqual(args[args.index("--permission-mode") + 1], "dontAsk")
        tools = args[args.index("--allowedTools") + 1]
        self.assertNotIn("browseros", tools)
        self.assertNotIn("Bash(*)", tools)
        # Guards: a planted line in a page making the coordinator run any Python or download anything.
        self.assertNotIn("Bash(python3 *)", tools)
        for tool in tools.split(","):
            if tool.startswith("Bash("):
                self.assertTrue(tool.startswith(f'Bash("{pathlib.Path(sys.executable).as_posix()}" '
                                                f'"{settings.PLUGIN_ROOT.as_posix()}/scripts/'), tool)
        # Guards: a timer run writing outside the research folder (shell profiles, Claude settings, plugin scripts).
        self.assertIn(f"Write({run.rule_path(run.runlog.base())}/**)", tools)
        self.assertNotIn("Write,", tools + ",")
        # Guards: a planted line making a timer run read ~/.ssh and send it out as a save.py link; and a run that
        # cannot load its own skill under dontAsk.
        self.assertNotIn("Read,", tools + ",")
        # Grep prints file contents and Glob lists names, with no path limit: either would undo the Read limit.
        for bare in ("Grep", "Glob"):
            self.assertNotIn(bare + ",", tools + ",")
        self.assertIn(f"Read({run.rule_path(run.runlog.base())}/**)", tools)
        self.assertIn(f"Read({run.rule_path(self.brief.resolve())})", tools)
        self.assertIn("Skill(search-once:research)", tools)

    def test_a_timer_run_has_a_hard_dollar_stop_for_its_depth(self):
        # Guards: a timer run spending past its limit because the coordinator's own tokens are not counted.
        run.start("t", "r", str(self.brief))
        args = json.loads(self.args.read_text(encoding="utf-8"))
        depth = run.runlog.brief_depth(self.brief.read_text(encoding="utf-8")) or "medium"
        caps = settings.load()["timer"]["max_budget_usd"]
        self.assertEqual(float(args[args.index("--max-budget-usd") + 1]), caps.get(depth, caps["medium"]))

    def test_windows_paths_are_written_as_rules(self):
        # Guards: a Windows timer run whose path rules never match, so every write is refused.
        if os.name == "nt":
            self.assertTrue(run.rule_path("C:/Users/a b/research").startswith("//c/Users/a b/research"))
        self.assertTrue(run.rule_path(self.folder.name).startswith("//"))
        self.assertNotIn("\\", run.rule_path(self.folder.name))

    def test_a_timer_run_never_gets_the_logged_in_browser_even_when_browser_is_neo(self):
        # Guards: a planted line in a page driving the person's signed-in accounts during a run nobody watches.
        self.own.write_text(json.dumps(dict(self.values, browser="neo")))
        run.start("t", "r", str(self.brief))
        self.assertNotIn("browseros", json.dumps(json.loads(self.args.read_text())))


if __name__ == "__main__":
    unittest.main()
