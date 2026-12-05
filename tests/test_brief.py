"""Tests for scripts/brief.py: the research brief gate.

Test cases:
- The blank template is not complete: every "<fill" line is named, and
  its Approval part says the person has not said go.
- A filled brief passes, and the command exits 0.
- A missing part, an empty part, a blank question or "done when" ("" or
  "-"), too few different routes, a coin with no source, and too few or
  too many coins are each named; the command exits 1.
- A brief missing only the person's go is "ready for go", not complete; a blank
  approval line does not pass.
- Routes split by ";" count; a "## " line inside a code block is not a
  part; the marker is found in any case.
- The parts settings/ names (questions, coins, approval) are parts of
  the template, so the two cannot drift apart.
"""

import contextlib
import io
import pathlib
import tempfile
import unittest

import sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import settings  # noqa: E402
import brief  # noqa: E402

RESEARCH = settings.load()["brief"]
TEMPLATE = (settings.PLUGIN_ROOT / RESEARCH["template"]).read_text(
    encoding="utf-8")


def coin_rows(count: int) -> str:
    """A coins table with this many rows."""
    rows = [f"| Paper {n} | Q0 | It started the field |"
            for n in range(1, count + 1)]
    return "\n".join(["| Coin | Question | Why |", "|---|---|---|"] + rows)


def filled(routes: str = "papers, references, people",
           done_when: str = "Two surveys agree", coins: int = 3,
           drop: str = "", empty: str = "",
           question: str = "What kinds exist?",
           approval: str = "Approved by the person: 2026-11-17, \"go\"",
           extra: str = "") -> str:
    """A complete brief, changed by one argument to break it."""
    body = {
        "Your words": "Agents forget everything between chats.",
        "Purpose": "Design: a memory for any project.",
        "Questions": ("| # | Question | Done when | Routes |\n"
                      "|---|---|---|---|\n"
                      f"| Q0 | {question} | {done_when} | {routes} |"),
        "Out of scope": "none",
        "Must find": coin_rows(coins) + extra,
        "Names to pin down first": "none",
        "The map": "Zhang et al. 2024; check for a newer one first.",
        "Stop rules": "A round adds 5% or less and every coin is found.",
        "Last look": "Talks on YouTube; 10 unread results at random.",
        "Depth": "medium",
        "Approval": approval,
    }
    if drop:
        del body[drop]
    if empty:
        body[empty] = ""
    return "# Brief: test\n\n" + "\n\n".join(
        f"## {name}\n\n{text}" for name, text in body.items()) + "\n"


class BriefTest(unittest.TestCase):
    """The gate passes only a complete brief."""

    def test_blank_template_is_not_complete(self):
        missing = brief.problems(TEMPLATE, TEMPLATE)
        fill_lines = [line for line in TEMPLATE.splitlines()
                      if RESEARCH["unfilled_marker"] in line]
        named = [problem for problem in missing if "still to fill" in problem]
        # The Approval line is named as "not said go", not as a line.
        self.assertEqual(len(named), len(fill_lines) - 1)
        approval = RESEARCH["approval_part"]
        self.assertIn(f"{approval}: the person has not said go yet", missing)

    def test_filled_brief_passes(self):
        self.assertEqual(brief.problems(filled(), TEMPLATE), [])

    def test_missing_part_is_named(self):
        self.assertIn("part missing: The map",
                      brief.problems(filled(drop="The map"), TEMPLATE))

    def test_empty_part_is_named(self):
        self.assertIn("part empty: Out of scope",
                      brief.problems(filled(empty="Out of scope"), TEMPLATE))

    def test_question_without_done_when_is_named(self):
        self.assertIn("Q0: no \"done when\"",
                      brief.problems(filled(done_when=""), TEMPLATE))

    def test_too_few_routes_is_named(self):
        least = RESEARCH["min_routes_per_question"]
        missing = brief.problems(filled(routes="papers"), TEMPLATE)
        self.assertIn(f"Q0: 1 routes, needs {least}", missing)

    def test_blank_question_and_dash_done_when_are_named(self):
        missing = brief.problems(filled(question="", done_when="-"),
                                 TEMPLATE)
        self.assertIn("Q0: no question", missing)
        self.assertIn("Q0: no \"done when\"", missing)

    def test_same_route_three_times_is_one_route(self):
        missing = brief.problems(filled(routes="papers, Papers, papers"),
                                 TEMPLATE)
        self.assertTrue(any("Q0: 1 routes" in p for p in missing))

    def test_routes_split_by_semicolons_count(self):
        self.assertEqual(brief.problems(
            filled(routes="papers; references; people"), TEMPLATE), [])

    def test_coin_with_no_source_is_named(self):
        missing = brief.problems(filled(extra="\n| | | |"), TEMPLATE)
        self.assertIn("coin 4: needs its source and question", missing)

    def test_blank_approval_does_not_pass(self):
        missing = brief.problems(filled(approval="Approved by the person:"),
                                 TEMPLATE)
        approval = RESEARCH["approval_part"]
        self.assertEqual(missing, [
            f"{approval}: needs the date and the person's words in quotes"])

    def test_heading_inside_code_block_is_not_a_part(self):
        hidden = filled(drop="Approval") + "\n```\n## Approval\n```\n"
        self.assertIn("part missing: Approval",
                      brief.problems(hidden, TEMPLATE))

    def test_marker_found_in_any_case(self):
        missing = brief.problems(filled(empty="Purpose").replace(
            "## Purpose\n\n", "## Purpose\n\n<FILL: purpose>"), TEMPLATE)
        self.assertTrue(any("still to fill" in p for p in missing))

    def test_coins_out_of_range_are_named(self):
        for count in (RESEARCH["coins_min"] - 1, RESEARCH["coins_max"] + 1):
            missing = brief.problems(filled(coins=count), TEMPLATE)
            self.assertTrue(any(f"{count} coins" in p for p in missing))

    def test_good_example_passes_and_bad_example_fails(self):
        good = (settings.PLUGIN_ROOT / RESEARCH["good_example"]).read_text(
            encoding="utf-8")
        bad = (settings.PLUGIN_ROOT / RESEARCH["bad_example"]).read_text(
            encoding="utf-8")
        self.assertEqual(brief.problems(good, TEMPLATE), [])
        missing = brief.problems(bad, TEMPLATE)
        self.assertIn("part empty: Out of scope", missing)
        self.assertIn("Q1: no \"done when\"", missing)
        least = RESEARCH["min_routes_per_question"]
        self.assertIn(f"Q1: 1 routes, needs {least}", missing)

    def test_settings_parts_are_template_parts(self):
        headings = brief.parts(TEMPLATE)
        for key in ("questions_part", "coins_part", "approval_part"):
            self.assertIn(RESEARCH[key], headings)

    def test_command_exit_codes(self):
        with tempfile.TemporaryDirectory() as folder:
            good = pathlib.Path(folder) / "good.md"
            good.write_text(filled(), encoding="utf-8")
            bad = pathlib.Path(folder) / "bad.md"
            bad.write_text(TEMPLATE, encoding="utf-8")
            waiting = pathlib.Path(folder) / "waiting.md"
            waiting.write_text(filled(approval=RESEARCH["unfilled_marker"]),
                               encoding="utf-8")
            printed = io.StringIO()
            with contextlib.redirect_stdout(printed):
                self.assertEqual(brief.main(["check", str(good)]), 0)
                self.assertEqual(brief.main(["check", str(bad)]), 1)
                self.assertEqual(brief.main(["check", str(waiting)]), 1)
                self.assertEqual(brief.main(["nothing"]), 2)
            self.assertIn("ready for the person's go", printed.getvalue())


if __name__ == "__main__":
    unittest.main()
