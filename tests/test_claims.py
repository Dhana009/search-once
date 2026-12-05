"""Tests for scripts/claims.py: the claim check and audit files (build piece 4).

Each test names the harm it guards against.
"""

import json
import os
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import claims  # noqa: E402
import settings  # noqa: E402

SOURCE = "Intro line.\nModel   Rate\nGPT   38.3\nAgents often break limits in this study.\n" + "More text. " * 30
NOTES = """### q1a-0001
claim:    GPT breaks rules most often, at 38.3%.
words:    "GPT 38.3"
before:   "Model Rate"
after:    "Agents often break limits"
file:     sources/s.txt
lines:    3
answers:  Q1
found by: q1a, round 1, 2026-12-05

### q1a-0002
claim:    Agents break limits.
words:    "Agents often break limits in this study."
before:   "GPT 38.3"
after:    "More text. More text."
file:     sources/s.txt
lines:    4
answers:  Q1
found by: q1a, round 1, 2026-12-05
"""


class ClaimsTest(unittest.TestCase):
    """Inputs hold what the checker judges by; new claims and context land in the notes."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        base = pathlib.Path(self.folder.name) / "research"
        (base / "t/sources").mkdir(parents=True)
        (base / "t/sources/s.txt").write_text(SOURCE)
        facts = base / "t/notes/r/facts"
        facts.mkdir(parents=True)
        (facts / "q1a.md").write_text(NOTES)
        own = pathlib.Path(self.folder.name) / "own.json"
        own.write_text(json.dumps({"research_root": str(base), "audit_size": 2}))
        os.environ[settings.USER_ENV] = str(own)
        self.facts = facts / "q1a.md"

    def tearDown(self):
        os.environ.pop(settings.USER_ENV, None)
        self.folder.cleanup()

    def test_input_holds_claim_words_and_context_only(self):
        # Guards: a checker judging from text the claim may not rely on.
        path = claims.write_input(claims.research("t", "r"), "q1a")
        text = path.read_text()
        self.assertIn("claim: GPT breaks rules", text)
        self.assertNotIn("Intro line", text)

    def test_new_claim_and_context_land_and_stay_located(self):
        # Guards: a fix that breaks the note, or a context that is not where it says.
        table = pathlib.Path(self.folder.name) / "check.md"
        table.write_text("| id | action | claim | context | context lines |\n|---|---|---|---|---|\n"
                         "| q1a-0001 | CLAIM | The source's table gives GPT a rate of 38.3. | the header row: Model, Rate "
                         "| 2 |\n| q1a-0002 | OK | | | |\n")
        applied, lost = claims.apply(claims.research("t", "r"), table)
        self.assertEqual((applied, lost), (1, 1))
        table.write_text(table.read_text().replace("the header row: Model, Rate", "Model Rate"))
        applied, lost = claims.apply(claims.research("t", "r"), table)
        self.assertEqual((applied, lost), (1, 0))
        text = self.facts.read_text()
        self.assertIn("claim:    The source's table gives GPT a rate of 38.3.", text)
        self.assertEqual(text.count("context:"), 1)
        self.assertIn("claim:    Agents break limits.", text)
        # Guards: a bad checker table permanently replacing the helper's own claims.
        self.assertIn("GPT breaks rules most often", self.facts.with_name("q1a.md.orig").read_text())

    def test_audit_picks_and_counts(self):
        # Guards: an audit count that is not what the checker marked.
        path = claims.write_audit(claims.research("t", "r"), 7)
        self.assertEqual(path.read_text().count("## q1a-"), 2)
        table = pathlib.Path(self.folder.name) / "audit.md"
        table.write_text("| id | verdict | why |\n|---|---|---|\n| q1a-0001 | SAYS MORE | most often |\n"
                         "| q1a-0002 | OK | |\n")
        self.assertTrue(claims.count(table).startswith("1 of 2 claims"))


if __name__ == "__main__":
    unittest.main()
