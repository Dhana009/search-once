"""Tests for scripts/automation_brief.py and brief.py check on an automation brief ("automation v1").

Each test names the harm it guards.
"""

import contextlib
import datetime
import io
import os
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import automation_brief  # noqa: E402
import brief  # noqa: E402
import settings  # noqa: E402

EXAMPLE = (settings.PLUGIN_ROOT / "skills/automations/brief-example-ai-briefing.md").read_text(encoding="utf-8")
TEMPLATE = (settings.PLUGIN_ROOT / "skills/automations/brief-template.md").read_text(encoding="utf-8")


def check(text: str) -> tuple:
    """brief.py check on text: (exit code, output)."""
    with tempfile.TemporaryDirectory() as folder:
        path = pathlib.Path(folder) / "brief.md"
        path.write_text(text, encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = brief.main(["check", str(path)])
    return code, out.getvalue()


class AutomationBriefTest(unittest.TestCase):
    """Only a complete automation brief passes, and code reads it the same way every time."""

    def setUp(self):
        os.environ["CLAUDE_PLUGIN_DATA"] = tempfile.mkdtemp()  # the person's Home switches never reach a test

    def tearDown(self):
        os.environ.pop("CLAUDE_PLUGIN_DATA", None)

    def test_the_ai_briefing_passes(self):
        # Guards: the first automation (the AI digest) refused by its own check, so it could never be added.
        code, out = check(EXAMPLE)
        self.assertEqual(code, 0, out)
        self.assertIn("Automation brief complete: ai-briefing", out)

    def test_the_blank_template_names_every_fill(self):
        # Guards: a half-written brief added and run on a schedule with parts still to fill.
        code, out = check(TEMPLATE)
        self.assertEqual(code, 1)
        fills = [line for line in TEMPLATE.splitlines() if "<fill" in line]
        self.assertEqual(out.count("still to fill"), len(fills))

    def test_each_broken_part_is_named(self):
        # Guards: a brief that would schedule nothing, read no source or rank with no rule passing the check.
        cases = {
            "- 10:00\n- 18:00": ("- 25:00", "is not a time"),
            "Count: 5": ("Count: none", "Count"),
            "| X | https://x.com/home | neo |": ("| X | x.com | neo |", "needs a link"),
            "| Little Might | https://littlemight.com/writing/ | web |":
                ("| Little Might | https://littlemight.com/writing/ | email |", "way must be"),
            "# Automation: ai-briefing": ("# Automation: AI Briefing!", "lower-case"),
            "## Report to\n\nhub notice": ("## Report to\n\nan email", "Report to"),
            "## Size\n\nultra-light": ("## Size\n\nhuge", "Size"),
            "- 18:00": ("- 18:00 funday", "unknown day"),
        }
        for good, (bad, said) in cases.items():
            with self.subTest(bad=bad):
                self.assertIn(good, EXAMPLE)
                code, out = check(EXAMPLE.replace(good, bad))
                self.assertEqual(code, 1, out)
                self.assertIn(said, out)

    def test_without_the_version_line_it_is_not_an_automation(self):
        # Guards: a brief with no version line run as an automation (its contract version unknown).
        bare = EXAMPLE.replace("automation v1\n", "\n")
        self.assertEqual(check(bare)[0], 1)
        self.assertIn("version line", " ".join(automation_brief.problems(bare)))

    def test_a_missing_part_is_named_but_topic_is_optional(self):
        # Guards: a brief with no Never part sending what the person banned; a brief refused for an optional part.
        no_never = EXAMPLE.replace("## Never", "## Not a part")
        self.assertIn("part missing: Never", check(no_never)[1])
        no_topic = EXAMPLE.split("## Topic")[0]
        self.assertEqual(check(no_topic)[0], 0)
        self.assertEqual(automation_brief.parse(no_topic)["topic"], "")

    def test_parse_reads_the_contract(self):
        # Guards: ranking, the schedule and the fetch list reading different values from the one the person approved.
        found = automation_brief.parse(EXAMPLE)
        self.assertEqual(found["count"], 5)
        self.assertEqual(found["minimum_score"], 5.0)
        self.assertEqual(found["most_per_category"], 2)
        self.assertEqual([(t["hour"], t["minute"]) for t in found["times"]], [(10, 0), (18, 0)])
        self.assertEqual(found["ceiling"], 300000)
        self.assertEqual(sum(c["weight"] for c in found["criteria"]), 10)
        self.assertEqual(found["topic"], "ai-briefing")
        self.assertNotIn("x.com", automation_brief.domains(found))  # neo rows are never fetched on the web
        self.assertIn("news.ycombinator.com", automation_brief.domains(found))

    def test_never_entries_end_and_pause(self):
        # Guards: a muted topic staying muted forever after its end date, or a paused entry still filtering.
        text = EXAMPLE.replace("- funding, valuations, hiring, executive drama",
                               "- funding (until 2026-12-10)\n- crypto (paused)")
        found = automation_brief.parse(text, datetime.date(2026, 12, 6))
        self.assertIn("funding", found["never"])
        self.assertNotIn("crypto", " ".join(found["never"]))
        self.assertNotIn("funding", automation_brief.parse(text, datetime.date(2026, 12, 11))["never"])

    def test_size_as_a_token_count(self):
        # Guards: a person's own ceiling ("200k") read as no ceiling at all.
        values = settings.load()
        self.assertEqual(automation_brief.size_ceiling("200k", values), 200000)
        self.assertEqual(automation_brief.size_ceiling("150000 tokens", values), 150000)
        self.assertEqual(automation_brief.size_ceiling("light", values), values["depths"]["light"]["token_ceiling"])

    def test_a_message_plan_is_plain_words_of_a_limited_length(self):
        # Guards: a plan so long or so technical (code, a table, a web address) that the run's packing step goes wrong
        # or costs far more than the person was told; the template's own explanation run as someone's plan.
        limit = settings.load()["automations"]["message_plan_chars"]
        plan = "One message with all Anthropic and OpenAI items, best first. Every other item its own message."
        good = EXAMPLE + f"\n## Message plan\n\n{plan}\n"
        self.assertEqual(check(good)[0], 0, check(good)[1])
        self.assertEqual(automation_brief.parse(good)["plan"], plan)
        cases = {"word " * (limit // 5 + 1): "at most", "Put links like https://a.dev first.": "plain words only",
                 "| a | b |\n|---|---|": "plain words only",
                 brief.parts(TEMPLATE)["Message plan"]: "still the template's explanation"}
        for bad, said in cases.items():
            with self.subTest(said=said):
                code, out = check(EXAMPLE + f"\n## Message plan\n\n{bad}\n")
                self.assertEqual(code, 1, out)
                self.assertIn(said, out)

    def test_the_old_message_style_is_still_checked(self):
        # Guards: a brief with the old Message style part refused, or a misspelt style run as the default unseen.
        self.assertEqual(check(EXAMPLE + "\n## Message style\n\ndigest\n")[0], 0)
        self.assertIn("Message style: digets is not one of", check(EXAMPLE + "\n## Message style\n\ndigets\n")[1])

    def test_a_research_brief_is_not_read_as_an_automation(self):
        # Guards: the research gate switched off for research briefs by the new automation check.
        research = (settings.PLUGIN_ROOT / "skills/research/brief-example-good.md").read_text(encoding="utf-8")
        self.assertFalse(automation_brief.is_automation(research))
        self.assertIn("Brief complete", check(research)[1])


class AccessColumnsTest(unittest.TestCase):
    """The Access table only grows: Query and Actor are optional, Way defaults to auto (design 4c)."""

    def setUp(self):
        os.environ["CLAUDE_PLUGIN_DATA"] = tempfile.mkdtemp()

    def tearDown(self):
        os.environ.pop("CLAUDE_PLUGIN_DATA", None)

    def access(self, table: str) -> str:
        start, end = EXAMPLE.index("| Source | Link | Way |"), EXAMPLE.index("## Report to")
        return EXAMPLE[:start] + table + "\n\n" + EXAMPLE[end:]

    def test_a_brief_of_three_columns_still_reads_the_same(self):
        # Guards: every brief written before phase (b) refused or read wrongly once the new columns came (Hyrum's Law).
        found = automation_brief.parse(EXAMPLE)
        self.assertEqual(found["access"][0], {"source": "Hacker News", "link": "https://news.ycombinator.com/",
                                              "way": "web", "query": "", "actor": ""})

    def test_new_columns_any_order_and_way_auto_by_default(self):
        # Guards: a source with no Way refused, or Query and Actor read from the wrong column.
        text = self.access("| Source | Way | Link | Actor | Query |\n|---|---|---|---|---|\n"
                           "| LinkedIn | | https://www.linkedin.com/ | harvestapi/linkedin-post-search | AI agents |\n"
                           "| Evals | auto | | | LLM eval tools |")
        self.assertEqual(automation_brief.problems(text), [])
        rows = automation_brief.parse(text)["access"]
        self.assertEqual((rows[0]["way"], rows[0]["actor"], rows[0]["query"]),
                         ("auto", "harvestapi/linkedin-post-search", "AI agents"))
        self.assertEqual((rows[1]["link"], rows[1]["query"]), ("", "LLM eval tools"))

    def test_bad_new_columns_are_named(self):
        # Guards: a source no route can ever read (no link, no query) or an Actor that can never run, passing.
        cases = {"| A | | auto | | |": "or a Query", "| A | https://a.dev/ | web | | me/actor |": "only with way auto",
                 "| A | https://a.dev/ | apify | | not an actor |": "Apify actor's name",
                 "| A | https://a.dev/ | carrier pigeon | | |": "way must be"}
        for line, said in cases.items():
            with self.subTest(line=line):
                text = self.access("| Source | Link | Way | Query | Actor |\n|---|---|---|---|---|\n" + line)
                self.assertIn(said, " ".join(automation_brief.problems(text)))

    def test_a_sign_in_site_read_auto_with_no_neo_row_gets_a_note(self):
        # Guards: the person expecting X in every briefing when no neo row means it needs Apify or is skipped.
        text = self.access("| Source | Link | Way |\n|---|---|---|\n| X | https://x.com/search?q=ai | auto |")
        code, out = check(text)
        self.assertEqual(code, 0, out)
        self.assertIn("note: X (x.com) usually needs a sign-in", out)
        self.assertNotIn("note:", check(EXAMPLE)[1])  # the example reads X with neo

    def test_a_template_row_of_the_new_shape(self):
        # Guards: setup copying a template whose Access header lacks the new columns, so nobody learns of them.
        self.assertIn("| Source | Link | Way | Query | Actor |", TEMPLATE)


if __name__ == "__main__":
    unittest.main()
