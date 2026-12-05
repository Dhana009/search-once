"""Tests for scripts/write_guard.py: the plugin's workers write only inside the research folder.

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
import write_guard  # noqa: E402


class WriteGuardTest(unittest.TestCase):
    """A helper's writes inside and outside the research folder, and other agents' writes."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.base = pathlib.Path(self.folder.name) / "research"
        (self.base / "t/notes").mkdir(parents=True)
        own = pathlib.Path(self.folder.name) / "own.json"
        own.write_text(json.dumps({"research_root": str(self.base)}))
        os.environ[settings.USER_ENV] = str(own)

    def tearDown(self):
        os.environ.pop(settings.USER_ENV, None)
        self.folder.cleanup()

    def call(self, path, agent="search-once:research-helper"):
        return {"agent_type": agent, "cwd": self.folder.name, "tool_input": {"file_path": str(path)}}

    def test_a_helper_writes_its_notes(self):
        # Guards: the guard stopping the work it exists for.
        self.assertEqual(write_guard.refused(self.call(self.base / "t/notes/r/q1a.md")), "")

    def test_a_helper_cannot_write_outside_the_research_folder(self):
        # Guards: a planted line making a helper rewrite a plugin script, a shell profile or Claude's settings.
        for target in (settings.PLUGIN_ROOT / "scripts/save.py", pathlib.Path.home() / ".zshrc",
                       self.base / "t/../../outside.md", "research/../x.md"):
            self.assertIn("may write only inside", write_guard.refused(self.call(target)), target)

    def test_a_link_out_of_the_research_folder_is_refused(self):
        # Guards: a symlink inside the research folder that points at a plugin script.
        link = self.base / "t/notes/link.py"
        try:
            link.symlink_to(settings.PLUGIN_ROOT / "scripts" / "save.py")
        except OSError:
            self.skipTest("this system does not let a test make a link (Windows without developer mode)")
        self.assertIn("may write only inside", write_guard.refused(self.call(link)))

    def test_another_drive_is_outside(self):
        # Guards: on Windows a path on another drive crashing the check, which would let the write through.
        call = self.call("Z:/elsewhere/x.md" if os.name == "nt" else "/x.md")
        self.assertIn("may write only inside", write_guard.refused(call))

    def test_other_agents_and_the_main_session_are_untouched(self):
        # Guards: the plugin blocking every other agent's writes in every session.
        self.assertEqual(write_guard.refused(self.call(pathlib.Path.home() / "x.md", agent="general-purpose")), "")
        self.assertEqual(write_guard.refused({"tool_input": {"file_path": "/tmp/x"}}), "")


if __name__ == "__main__":
    unittest.main()
