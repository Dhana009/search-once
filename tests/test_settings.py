"""Tests for scripts/settings.py and the plugin's shape (build piece 1).

Each test names the harm it guards against.
"""

import json
import os
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import settings  # noqa: E402

ROOT = settings.PLUGIN_ROOT


class SettingsTest(unittest.TestCase):
    """Defaults, the person's own values, and keys kept out."""

    def setUp(self):
        # ISOLATE_HOME: the person's own Home switches (home.json in the plugin's data folder) never reach a test.
        self.home = tempfile.TemporaryDirectory()
        os.environ["CLAUDE_PLUGIN_DATA"] = self.home.name
        self.folder = tempfile.TemporaryDirectory()
        self.own = pathlib.Path(self.folder.name) / "settings.json"
        os.environ[settings.USER_ENV] = str(self.own)

    def tearDown(self):
        os.environ.pop("CLAUDE_PLUGIN_DATA", None)
        self.home.cleanup()
        os.environ.pop(settings.USER_ENV, None)
        self.folder.cleanup()

    def test_defaults_are_free_and_sonnet_medium(self):
        # Guards: a fresh install that needs a login, a paid service or Opus
        # (requirements R12; the owner: "Sonet medium is enough").
        values = settings.load()
        self.assertEqual(values["browser"], "obscura")  # no logged-in browser unless the person picks it
        self.assertEqual(values["paid_services"], {})
        for role in values["models"].values():
            self.assertEqual((role["model"], role["effort"]), ("sonnet", "medium"))
        self.assertEqual({name for name in values["depths"] if not name.startswith("_")},
                         {"ultra-light", "light", "medium", "deep"})

    def test_persons_values_lie_over_the_defaults(self):
        # Guards: a person's change lost, or a nested default wiped out.
        self.own.write_text(json.dumps({"research_root": "notes/research",
                                        "depths": {"light": {"rounds": 2}}}))
        values = settings.load()
        self.assertEqual(values["research_root"], "notes/research")
        self.assertEqual(values["depths"]["light"]["rounds"], 2)
        self.assertEqual(values["depths"]["light"]["sources"], 5)

    def test_the_home_switches_reach_the_settings_and_the_persons_file_wins(self):
        # Guards: a switch on plugboard's Home that does nothing, or one that silently undoes the person's own file.
        data = pathlib.Path(self.folder.name) / "data"
        data.mkdir()
        (data / ".search-once").touch()
        (data / settings.HOME_FILE).write_text(json.dumps(
            {"depth": "light", "daily_token_cap": "3", "browser": "BrowserOS neo"}))
        os.environ["CLAUDE_PLUGIN_DATA"] = str(data)
        try:
            values = settings.load()
            self.assertEqual((values["default_depth"], values["daily_cap_tokens"], values["browser"]),
                             ("light", 3_000_000, "neo"))
            self.own.write_text(json.dumps({"default_depth": "deep"}))
            self.assertEqual(settings.load()["default_depth"], "deep")
        finally:
            os.environ["CLAUDE_PLUGIN_DATA"] = self.home.name

    def test_a_key_in_settings_stops_the_plugin(self):
        # Guards: a secret key kept in a settings file that gets shared.
        self.own.write_text(json.dumps({"paid_services": {"grok": {"key": "xai-" + "a" * 40}}}))
        with self.assertRaises(ValueError):
            settings.load()


class ShapeTest(unittest.TestCase):
    """The plugin ships as a tool, with no research in it (requirements R17)."""

    def setUp(self):
        # The shipped defaults only, never the person's own settings file.
        self.folder = tempfile.TemporaryDirectory()
        os.environ[settings.USER_ENV] = str(pathlib.Path(self.folder.name) / "none.json")

    def tearDown(self):
        os.environ.pop(settings.USER_ENV, None)
        self.folder.cleanup()

    def test_ships_no_research_data(self):
        # Guards: a user installs the plugin and gets someone else's research.
        root = settings.load()["research_root"]
        # research_root is resolved against the folder the run starts in, so the
        # plugin folder must hold no folder of that name.
        self.assertFalse(pathlib.Path(root).is_absolute())
        self.assertFalse((ROOT / root).exists())
        for path in ROOT.rglob("*"):
            self.assertNotIn(path.suffix, {".pdf"}, path)

    def test_every_folder_has_a_readme(self):
        # Guards: a folder nobody can read the purpose of.
        for folder in [ROOT] + [p for p in ROOT.rglob("*") if p.is_dir()]:
            # agents/ cannot hold a README: Claude Code reads every .md file there as an agent;
            # the top README lists what agents/ holds instead.
            if folder.name == "agents" or any(part.startswith(".") or part == "__pycache__"
                                                for part in folder.relative_to(ROOT).parts):
                continue
            self.assertTrue((folder / "README.md").is_file(), folder)

    def test_nothing_personal_ships(self):
        # Guards: a home folder path or an email address in a file the plugin ships (it ships no knowledge,
        # nothing about the person who built it; 2026-12-05).
        import re
        import subprocess
        try:
            files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split()
        except OSError:  # no git (a bare machine): every file outside the tool folders
            files = [str(path.relative_to(ROOT)) for path in ROOT.rglob("*") if path.is_file()
                     and not {".git", ".fresheyes", "__pycache__"} & set(path.relative_to(ROOT).parts)]
        for name in files:
            if name.startswith("tests/"):
                continue
            text = (ROOT / name).read_text(encoding="utf-8", errors="ignore")
            self.assertNotRegex(text, r"/Users/[a-z]|/home/[a-z]", name)
            self.assertNotRegex(text, r"[\w.]+@[\w-]+\.(com|org|net|io)\b", name)


if __name__ == "__main__":
    unittest.main()
