"""Tests for scripts/briefing.py: the briefing file, its README line, seen.json and today.json.

Each test names the harm it guards.
"""

import datetime
import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import briefing  # noqa: E402

NOW = datetime.datetime(2026, 12, 6, 10, 2)
PICK = {"line": "Tool X lets agents read PDFs\nfast", "link": "https://x.dev", "score": 7.5, "reason": "you use PDFs"}
ALSO = {"line": "Other thing", "link": "https://o.dev", "score": 3.0}


class BriefingTest(unittest.TestCase):
    """The briefing keeps the contract's shape; nothing sent is sent again."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.folder.name)

    def tearDown(self):
        self.folder.cleanup()

    def test_the_contract_shape(self):
        # Guards: Unfold, memory or the hub misreading a briefing whose shape drifted (the contract only grows).
        body = briefing.text("ai-briefing", {"picks": [PICK], "also": [ALSO], "sent_before": 2, "never": 1},
                             NOW, 91000, 300000, ["X (neo: a later version)"], 5)
        lines = body.splitlines()
        self.assertEqual(lines[0], "# ai-briefing · 2026-12-06 10:02")
        self.assertIn("- Tool X lets agents read PDFs fast (https://x.dev) · 7.5/10 · you use PDFs", lines)
        self.assertIn("## Also seen", lines)
        self.assertIn("- Other thing (https://o.dev)", lines)
        self.assertIn("Tokens: 91000 of 300000", lines)
        self.assertIn("Skipped: X (neo: a later version); 2 sent before; 1 under Never", lines)

    def test_a_quiet_day_says_so(self):
        # Guards: an empty briefing that reads as a broken run.
        body = briefing.text("a", {"picks": [], "also": [], "sent_before": 0, "never": 0}, NOW, 1, 2, [], 5)
        self.assertIn("Nothing at or above the minimum score (5) this time; nothing sent.", body)

    def test_file_and_readme_line_newest_first(self):
        # Guards: a briefing that later research on the topic cannot find, or one overwriting another.
        first = briefing.write(self.root, "ai", "ai-briefing", "one", NOW)
        briefing.add_readme_line(self.root, "ai", first, "2026-12-06 10:02 ai-briefing: 1 pick")
        again = briefing.write(self.root, "ai", "ai-briefing", "two", NOW)
        briefing.add_readme_line(self.root, "ai", again, "second")
        self.assertEqual(first.name, "2026-12-06-1002-ai-briefing.md")
        self.assertEqual(again.name, "2026-12-06-1002-ai-briefing-2.md")
        self.assertEqual(first.read_text(encoding="utf-8"), "one")
        readme = (self.root / "ai" / "README.md").read_text(encoding="utf-8").splitlines()
        at = readme.index("## Quick")
        self.assertEqual(readme[at + 2], "- [second](quick/2026-12-06-1002-ai-briefing-2.md)")
        self.assertEqual(readme[at + 3], "- [2026-12-06 10:02 ai-briefing: 1 pick](quick/2026-12-06-1002-ai-briefing.md)")

    def test_readme_of_a_research_topic_keeps_its_text(self):
        # Guards: a briefing line wiping a research topic's own README.
        (self.root / "ai").mkdir()
        (self.root / "ai" / "README.md").write_text("# ai\n\nStart here: notes/x/index.md\n", encoding="utf-8")
        briefing.add_readme_line(self.root, "ai", self.root / "ai/quick/f.md", "b")
        text = (self.root / "ai" / "README.md").read_text(encoding="utf-8")
        self.assertIn("Start here: notes/x/index.md", text)
        self.assertTrue(text.endswith("## Quick\n\n- [b](quick/f.md)\n"))

    def test_seen_grows_and_matches_any_form_of_a_link(self):
        # Guards: an item sent again because its link came back with a slash or tracking tag.
        briefing.add_seen(self.root, ["https://x.dev/tool"], NOW.date())
        briefing.add_seen(self.root, ["https://y.dev"], NOW.date())
        data = json.loads((self.root / "seen.json").read_text(encoding="utf-8"))
        self.assertEqual(len(data["seen"]), 2)
        self.assertIn("x.dev/tool", briefing.seen_links(self.root))
        (self.root / "seen.json").write_text("{broken", encoding="utf-8")
        with self.assertRaises(ValueError):  # never read as "nothing sent before"
            briefing.seen_links(self.root)

    def test_today_json_holds_for_one_day(self):
        # Guards: a one-day change of weights or count still in force the next day.
        brief = {"criteria": [{"name": "Fits", "weight": 3}], "count": 5}
        (self.root / "today.json").write_text(json.dumps({"date": "2026-12-06", "weights": {"fits": 1}, "count": 2}))
        today = briefing.with_today(brief, self.root, datetime.date(2026, 12, 6))
        self.assertEqual((today["criteria"][0]["weight"], today["count"]), (1.0, 2))
        self.assertIs(briefing.with_today(brief, self.root, datetime.date(2026, 12, 7)), brief)


if __name__ == "__main__":
    unittest.main()
