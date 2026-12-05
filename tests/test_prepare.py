"""Tests for scripts/prepare.py: the research-output v1
checks (docs/designs/research-plugin/prepare.md, "The checks code runs").

Each test builds a small research in a temporary folder, breaks one thing,
and asserts the check that guards it fails, and only for that reason.
"""

import pathlib
import tempfile
import unittest

import sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import settings  # noqa: E402
import prepare  # noqa: E402

PREP = settings.load()["prepare"]

SOURCE = (
    "Agents often break limits.\n"
    "The share was 38.33% of episodes in the sample.\n"
    "\f"
    "Labels were made by an LLM judge for every record here.\n"
    "Another line with other words in it.\n"
)

NOTE_ONE = """### q1-0001
claim:    Breaking a stated limit made up 38.33% of episodes.
words:    "38.33% of episodes"
before:   "The share was"
after:    "in the sample."
file:     sources/tang-2026-fail.txt
lines:    2
answers:  Q1
found by: q1, round 1, 2026-12-04
"""

NOTE_TWO = """### q1-0002
claim:    The labels were made by an LLM judge.
words:    "made by an LLM judge"
before:   "Labels were"
after:    "for every record"
file:     sources/tang-2026-fail.txt
lines:    3
answers:  outside the question
why kept: it says how far to trust the rates
found by: q1, round 1, 2026-12-04
"""

REPORT = """# Report

**For:** tests

## Q1 What goes wrong

**C1.1 Breaking a stated limit is the most common breakdown.** Breaking a
limit made up 38.33% of episodes in Tang 2026 [q1-0001]. The labels were
"made by an LLM judge" [q1-0002].

## How far to trust this

| Idea | How sure |
|---|---|
| C1.1 | 1 independent |
"""

INDEX = """# Front door

{count}

- C1.1 Breaking a stated limit is the most common breakdown · 1 independent · q1-0001
- Outside the question: 1 notes, not listed here
"""


class PrepareTest(unittest.TestCase):
    """One good research passes; each broken promise is caught."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.topic = pathlib.Path(self.folder.name)
        self.files = {
            "README.md": PREP["start_line"].format(report="r") + "\n\n# T\n",
            "sources/README.md": ("| File | Title | Licence |\n|---|---|---|\n"
                                  "| tang-2026-fail.txt | Tang | unknown |\n"),
            "sources/tang-2026-fail.txt": SOURCE,
            "notes/r/brief.md": ("## Questions\n\n| # | Question |\n|---|---|\n"
                                 "| Q1 | What goes wrong? |\n"),
            "notes/r/facts/README.md": PREP["contract_version"] + "\n",
            "notes/r/facts/q1.md": NOTE_ONE + "\n" + NOTE_TWO,
            "notes/r/index.md": INDEX.format(count=PREP["count_line_start"]),
            "notes/r/q1-ledger.md": ("| File | Verdict |\n|---|---|\n"
                                     "| sources/tang-2026-fail.txt | useful |\n"),
            "r.md": REPORT,
        }

    def tearDown(self):
        self.folder.cleanup()

    def failures(self, which=tuple(range(1, 13)), **changes) -> list:
        """Writes the research with these files changed, runs the checks."""
        for name, text in {**self.files, **changes}.items():
            path = self.topic / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        return prepare.run(prepare.Research(self.topic, "r"), which)

    def numbers(self, failures: list) -> set:
        """The check numbers that failed."""
        return {int(failure.split()[0]) for failure in failures}

    def test_good_research_passes_and_code_writes_its_fields(self):
        # Guards: a sound research is blocked from "done" by a false alarm,
        # or a note is left without the status and page only code writes.
        self.assertEqual(self.failures(), [])
        facts = (self.topic / "notes/r/facts/q1.md").read_text(encoding="utf-8")
        self.assertIn("status:   located", facts)
        self.assertIn("page:     1", facts)
        self.assertIn("page:     2", facts)
        index = (self.topic / "notes/r/index.md").read_text(encoding="utf-8")
        self.assertIn("notes 2 · located 2 · not located 0", index)

    def test_words_not_in_the_source_are_not_located(self):
        # Guards: a quote typed from memory passes as found in the source,
        # and a report sentence rests on it.
        broken = self.files["notes/r/facts/q1.md"].replace(
            '"38.33% of episodes"', '"38.3% of all episodes"')
        failures = self.failures(**{"notes/r/facts/q1.md": broken})
        self.assertTrue({1, 5} <= self.numbers(failures))
        facts = (self.topic / "notes/r/facts/q1.md").read_text(encoding="utf-8")
        self.assertIn("status:   not located", facts)

    def test_context_must_be_on_its_lines(self):
        # Guards: a claim leans on a table header or defining sentence
        # that is not where the note says, so the claim's meaning is
        # unchecked (pilot Result 6).
        good = NOTE_ONE.replace("lines:    2\n", 'lines:    2\ncontext:  "Agents often break limits."\ncontext lines: 1\n')
        self.assertEqual(self.failures(**{"notes/r/facts/q1.md": good + "\n" + NOTE_TWO}), [])
        bad = good.replace("context lines: 1", "context lines: 4")
        self.assertIn(1, self.numbers(self.failures(**{"notes/r/facts/q1.md": bad + "\n" + NOTE_TWO})))

    def test_a_look_alike_passage_is_not_one_place(self):
        # Guards: a note silently points at the wrong one of two passages.
        source = SOURCE + "The share was 38.33% of episodes in the sample.\n"
        failures = self.failures(**{"sources/tang-2026-fail.txt": source})
        self.assertEqual(self.numbers(failures), {2, 5, 6})

    def test_words_may_end_next_to_punctuation(self):
        # Guards: a number beside a comma or a Markdown mark cannot be
        # stored at all, so helpers drop real facts (pilot step 3b).
        tight = NOTE_ONE.replace('"38.33% of episodes"', '"38.33%"').replace(
            '"The share was"', '"The share was"').replace(
            '"in the sample."', '"of episodes in the sample."')
        source = SOURCE.replace("38.33% of episodes", "38.33%, of episodes")
        tight = tight.replace('"of episodes in the sample."',
                              '", of episodes in the sample."')
        self.assertEqual(self.failures(**{
            "sources/tang-2026-fail.txt": source,
            "notes/r/facts/q1.md": tight + "\n" + NOTE_TWO,
            "r.md": REPORT.replace("38.33% of episodes in Tang", "38.33% in Tang")}), [])

    def test_a_wrong_page_is_listed_and_code_page_kept(self):
        # Guards: a reader is sent to the wrong PDF page.
        wrong = self.files["notes/r/facts/q1.md"].replace(
            "lines:    2\n", "lines:    2\npage:     7\n", 1)
        failures = self.failures(**{"notes/r/facts/q1.md": wrong})
        self.assertEqual(self.numbers(failures), {3})
        facts = (self.topic / "notes/r/facts/q1.md").read_text(encoding="utf-8")
        self.assertNotIn("page:     7", facts)

    def test_report_numbers_and_quotes_need_their_notes(self):
        # Guards: the report states a number or quote no source holds, or
        # with no source at all, or from a withdrawn note.
        invented = REPORT.replace("38.33%", "41.5%")
        uncited = REPORT.replace(" [q1-0001]", "")
        self.assertIn(5, self.numbers(self.failures(**{"r.md": invented})))
        self.assertIn(5, self.numbers(self.failures(**{"r.md": uncited})))
        withdrawn = self.files["notes/r/facts/q1.md"].replace(
            "answers:  Q1\n", "answers:  Q1\nwithdrawn: misread, 2026-12-04\n")
        self.assertIn(5, self.numbers(
            self.failures(**{"notes/r/facts/q1.md": withdrawn})))

    def test_how_sure_counts_and_source_years_need_no_note(self):
        # Guards: false alarms on "2 independent" or "Tang 2026", which no
        # source sentence holds and need none.
        report = REPORT.replace("[q1-0001].", "[q1-0001]. It rests on 2 "
                                "independent sources and Tang 2026 [q1-0001].")
        self.assertEqual(self.failures(**{"r.md": report}), [])

    def test_a_file_name_number_does_not_split_a_larger_number(self):
        # Guards: "$47,000" from a source named "...-47k-..." fails as
        # "000" (pilot step 3b), pushing the writer to reword numbers.
        source = SOURCE.replace("38.33% of episodes", "38.33% of episodes cost $47,000")
        note = NOTE_ONE.replace('"38.33% of episodes"', '"38.33% of episodes cost $47,000"')
        note = note.replace("tang-2026-fail.txt", "tang-47k-fail.txt")
        two = NOTE_TWO.replace("tang-2026-fail.txt", "tang-47k-fail.txt")
        report = REPORT.replace("38.33% of episodes in Tang 2026", "38.33% of episodes cost $47,000")
        files = {"sources/tang-47k-fail.txt": source,
                 "notes/r/facts/q1.md": note + "\n" + two, "r.md": report,
                 "sources/README.md": self.files["sources/README.md"].replace(
                     "tang-2026-fail", "tang-47k-fail"),
                 "notes/r/q1-ledger.md": self.files["notes/r/q1-ledger.md"].replace(
                     "tang-2026-fail", "tang-47k-fail")}
        del self.files["sources/tang-2026-fail.txt"]
        self.assertEqual(self.failures(**files), [])

    def test_a_question_with_no_notes_must_say_so(self):
        # Guards: a brief question silently left unanswered.
        brief = self.files["notes/r/brief.md"] + "| Q2 | Why? |\n"
        self.assertEqual(self.numbers(
            self.failures(**{"notes/r/brief.md": brief})), {6})
        said = REPORT + "\nFor Q2 no evidence found.\n"
        self.assertEqual(self.failures(
            **{"notes/r/brief.md": brief, "r.md": said}), [])

    def test_front_door_labels_and_sureness_agree_with_the_report(self):
        # Guards: the front door names an idea the report does not hold,
        # or gives it without how sure it is.
        index = INDEX.format(count=PREP["count_line_start"])
        renamed = index.replace("most common breakdown ·", "rare ·")
        unsure = index.replace(" · 1 independent", "")
        self.assertEqual(self.numbers(
            self.failures(**{"notes/r/index.md": renamed})), {7})
        self.assertEqual(self.numbers(
            self.failures(**{"notes/r/index.md": unsure})), {7})

    def test_extras_need_a_reason_and_ids_are_unique(self):
        # Guards: kept extras nobody can judge later; two notes one id.
        no_reason = self.files["notes/r/facts/q1.md"].replace(
            "why kept: it says how far to trust the rates\n", "")
        twice = self.files["notes/r/facts/q1.md"].replace("q1-0002", "q1-0001")
        self.assertEqual(self.numbers(
            self.failures(**{"notes/r/facts/q1.md": no_reason})), {8})
        self.assertIn(9, self.numbers(
            self.failures(**{"notes/r/facts/q1.md": twice})))

    def test_a_useful_source_without_a_note_is_dropped(self):
        # Guards: a source a helper found useful silently left out.
        sibling = self.files["notes/r/q1-ledger.md"].replace(
            "tang-2026-fail.txt |", "tang-2026-fail.txt (+ .layout.txt) |")
        self.assertEqual(self.failures(**{"notes/r/q1-ledger.md": sibling}), [])
        ledger = self.files["notes/r/q1-ledger.md"] + "| sources/other.txt | useful |\n"
        failures = self.failures(**{"notes/r/q1-ledger.md": ledger})
        self.assertEqual(self.numbers(failures), {10})

    def test_every_idea_says_how_sure_in_the_trust_section(self):
        # Guards: an idea stated with no word on how far to trust it.
        report = REPORT.replace("| C1.1 | 1 independent |", "| - | - |")
        self.assertEqual(self.numbers(self.failures(**{"r.md": report})), {11})

    def test_contract_shape_and_index_rows(self):
        # Guards: a reader built for research-output v1 meets a folder that
        # is not v1, a source with no licence, or a file with no index row.
        self.assertEqual(self.numbers(self.failures(
            **{"notes/r/facts/README.md": "notes\n"})), {12})
        self.assertEqual(self.numbers(self.failures(
            **{"README.md": "# T\n"})), {12})
        no_licence = self.files["sources/README.md"].replace("| unknown |", "| |")
        self.assertEqual(self.numbers(self.failures(
            **{"sources/README.md": no_licence})), {12})
        self.assertEqual(self.numbers(self.failures(
            **{"sources/extra-2026.md": "text\n"})), {4})

    def test_code_writes_the_version_line_and_a_row_save_py_could_not_save_passes(self):
        # Guards: check 12 failing because no worker writes facts/README.md, and check 4 failing on the row save.py
        # writes for a page it could not save (run human-touch, 2026-12-05).
        self.files.pop("notes/r/facts/README.md")
        rows = self.files["sources/README.md"] + "| not saved: the fetch failed | Gone | unknown |\n"
        self.assertEqual(self.failures(**{"sources/README.md": rows}), [])
        readme = (self.topic / "notes/r/facts/README.md").read_text(encoding="utf-8")
        self.assertEqual(readme.split("\n")[0], PREP["contract_version"])

    def test_source_check_reports_without_writing(self):
        # Guards: the per-source check rewrites the facts file while the
        # helper is still writing it (pilot step 3a: a write was refused),
        # or misses a bad note from that source.
        self.failures(which=())
        facts = self.topic / "notes/r/facts/q1.md"
        broken = NOTE_ONE.replace('"38.33% of episodes"', '"38.3% of all"')
        facts.write_text(broken + "\n" + NOTE_TWO, encoding="utf-8")
        research = prepare.Research(self.topic, "r")
        notes = [n for n in research.notes
                 if prepare.source_key(n["file"]) == "tang-2026-fail"]
        lines = prepare.report_only(research, notes)
        self.assertEqual(lines[-1], "2 notes, 1 not located")
        self.assertTrue(prepare.report_failed(lines, notes))
        self.assertTrue(any(line.startswith("1 words: q1-0001") for line in lines))
        self.assertEqual(facts.read_text(encoding="utf-8"),
                         broken + "\n" + NOTE_TWO)

    def test_round_runs_only_the_round_checks(self):
        # Guards: the end-of-round check blocks on the report, which is
        # not written until the end.
        self.assertEqual(self.failures(which=prepare.ROUND_CHECKS,
                                       **{"r.md": "# Report\n\n1 2 3.\n"}), [])


if __name__ == "__main__":
    unittest.main()
