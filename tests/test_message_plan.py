"""Tests for scripts/message_plan.py: the guards on the messages the run writes by the person's plan, and the fallback.

No model and no relay: each test hands check or compose a fake model result. Every number comes from the settings.
Each test names the harm it guards.
"""

import json
import os
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import message_plan  # noqa: E402
import settings  # noqa: E402

PICKS = [{"line": "Claude Code adds plugins", "link": "https://anthropic.com/news/1", "category": "Anthropic",
          "reason": "new", "score": 8.0},
         {"line": "Codex finds failures", "link": "https://openai.com/index/2", "category": "OpenAI",
          "reason": "useful", "score": 7.5},
         {"line": "A PDF reader for agents", "link": "https://github.com/x/pdf", "category": "tool",
          "reason": "you read PDFs", "score": 6.0}]


def mine(**changed) -> list:
    """DJ's own plan, as a model would write it: Anthropic and OpenAI in one message, ranked; every other item alone."""
    messages = [{"title": "Anthropic and OpenAI", "body": "1. Claude Code adds plugins {1}\n2. Codex finds failures {2}",
                 "picks": [1, 2]},
                {"title": "A PDF reader for agents", "body": "Why: you read PDFs\n{3}", "picks": [3]}]
    for at, values in changed.items():
        messages[int(at[1:])].update(values)
    return messages


class MessagePlanTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        os.environ[settings.USER_ENV] = str(pathlib.Path(self.folder.name) / "own.json")  # the shipped values only
        os.environ["CLAUDE_PLUGIN_DATA"] = self.folder.name
        self.values = settings.load()
        self.auto = self.values["automations"]

    def tearDown(self):
        os.environ.pop(settings.USER_ENV, None)
        os.environ.pop("CLAUDE_PLUGIN_DATA", None)
        self.folder.cleanup()

    def failed(self, messages, picks=PICKS) -> str:
        notices, why = message_plan.check(messages, picks, self.values)
        self.assertEqual(notices, [])
        return why

    def test_the_persons_own_plan_needs_no_code(self):
        # Guards: a person's own way of packing the messages ("Anthropic and OpenAI in one, ranked; the rest alone")
        # needing a code change, as the three fixed styles did.
        notices, why = message_plan.check(mine(), PICKS, self.values)
        self.assertEqual(why, "")
        self.assertEqual(len(notices), 2)
        self.assertIn("1. Claude Code adds plugins https://anthropic.com/news/1", notices[0]["body"])
        self.assertEqual(notices[0]["link"], "")  # a message of several items is no one item's
        self.assertEqual(notices[1]["link"], "https://github.com/x/pdf")  # a reply to it comments on that item

    def test_an_unknown_number_fails(self):
        # Guards: a message pointing at an item that was never picked (a made-up or wrong link).
        self.assertIn("not a pick", self.failed(mine(m1={"body": "{4}", "picks": [4]})))

    def test_a_repeated_pick_fails(self):
        # Guards: the same item sent twice in one briefing.
        self.assertIn("pick 3 is in messages", self.failed(mine() + [{"title": "again", "body": "{3}", "picks": [3]}]))

    def test_a_lost_pick_fails(self):
        # Guards: a picked item, an always-list one too, silently left out of every message.
        self.assertIn("pick 3 in no message", self.failed(mine()[:1]))
        self.assertIn("differ", self.failed(mine(m1={"body": "Why: you read PDFs"})))  # listed, but its link lost

    def test_a_web_address_or_file_path_of_its_own_fails(self):
        # Guards: a link the model made up or copied from a page (not the ranked item's), or a path on the computer
        # that opens nothing on the phone.
        self.assertIn("web address", self.failed(mine(m1={"body": "see https://evil.example {3}"})))
        self.assertIn("web address", self.failed(mine(m1={"body": "see www.evil.example {3}"})))
        self.assertIn("file path", self.failed(mine(m1={"body": "/Users/me/briefing.md {3}"})))

    def test_too_many_messages_fail(self):
        # Guards: the phone flooded with more messages than the setting allows.
        picks = [dict(PICKS[0], link=f"https://a.dev/{n}") for n in range(self.auto["max_messages"] + 1)]
        many = [{"title": f"item {n}", "body": f"{{{n}}}", "picks": [n]} for n in range(1, len(picks) + 1)]
        self.assertIn("messages, at most", self.failed(many, picks))
        self.assertEqual(message_plan.check(many[:-2] + [
            {"title": "last two", "body": f"{{{len(picks) - 1}}} {{{len(picks)}}}", "picks": [len(picks) - 1, len(picks)]}],
            picks, self.values)[1], "")

    def test_too_long_a_message_fails(self):
        # Guards: Telegram refusing a message over its limit, so nothing arrives.
        long = "word " * (self.auto["telegram_limit"] // 5)
        self.assertIn("characters, at most", self.failed(mine(m1={"body": long + "{3}"})))

    def test_balanced_bold_on_titles_and_labels_passes(self):
        # Guards: the person's cards (format A: a bold title, bold labels, a blank line between items) refused, so
        # every briefing falls back to the fixed messages.
        card = "**A PDF reader for agents**\n\n**What it is:** a reader.\n\n**Why it's worth a look:** you read PDFs.\n\n{3}"
        notices, why = message_plan.check(mine(m1={"title": "**GITHUB**", "body": card}), PICKS, self.values)
        self.assertEqual(why, "")
        self.assertIn("**What it is:** a reader.", notices[1]["body"])
        self.assertTrue(notices[1]["body"].endswith("https://github.com/x/pdf"))  # the link stays last

    def test_broken_bold_fails_with_its_reason(self):
        # Guards: stray stars on the phone (a relay that cannot pair them shows them, or bolds half the message), and
        # a Skipped line that does not say what was wrong.
        cases = {"**big {3}": "no closing pair", "**** {3}": "empty", "** ** {3}": "empty",
                 "**one\n\ntwo** {3}": "across a blank line", "**a **b** c** {3}": "nested",
                 "***big*** {3}": "the mark '*'"}
        for body, said in cases.items():
            with self.subTest(body=body):
                why = self.failed(mine(m1={"body": body}))
                self.assertIn("message 2 is not plain text", why)
                self.assertIn(said, why)

    def test_other_marks_fail_with_their_reason(self):
        # Guards: code blocks, made-up [text](link) links, html, or single-star and underscore marks that the relay
        # strips, so the person reads mangled words where the plan expected bold.
        cases = {"```\ncode\n``` {3}": "code block", "[here](x) {3}": "[text](link)", "<b>big</b> {3}": "html tag",
                 "*big* {3}": "the mark '*'", "_big_ {3}": "the mark '_big_'", "`big` {3}": "the mark '`'",
                 "# Big\n{3}": "the mark '#'"}
        for body, said in cases.items():
            with self.subTest(body=body):
                self.assertIn(said, self.failed(mine(m1={"body": body})))
        self.assertEqual(message_plan.marks("snake_case and 3 > 2"), "")  # ordinary words are not marks

    def test_the_stars_do_not_count_toward_the_limit(self):
        # Guards: a message that fits on the phone refused (and the briefing falling back) only because its bold
        # stars were counted as characters the person sees.
        title, link = "A PDF reader for agents", PICKS[2]["link"]
        room = self.auto["telegram_limit"] - len(title) - 1 - len(link)
        words = "x" * (room - 2)  # with the two spaces before the link, what the person sees fills the limit exactly
        self.assertIn("characters, at most", self.failed(mine(m1={"body": f"x{words}  {{3}}"})))  # one more: too long
        self.assertEqual(message_plan.check(mine(m1={"body": f"**{words}**  {{3}}"}), PICKS, self.values)[1], "")

    def test_a_cut_never_lands_inside_a_bold_pair(self):
        # Guards: a fallback message cut in the middle of a bold label, leaving a lone ** the relay cannot pair.
        text = "**What it is:** a reader.\n**Why it's worth a look:** you read PDFs."
        for limit in range(1, len(text)):
            with self.subTest(limit=limit):
                cut = message_plan._cut(text, limit)
                self.assertLessEqual(len(cut), limit)
                self.assertEqual(message_plan.marks(cut), "")
        self.assertEqual(message_plan._cut(text, 40), "**What it is:** a reader.")  # split earlier, at the line end

    def test_only_http_links_are_sent(self):
        # Guards: a pick whose link is not a web page (javascript:, file:) opened from the phone.
        picks = PICKS[:2] + [dict(PICKS[2], link="javascript:alert(1)")]
        self.assertIn("not http or https", self.failed(mine(), picks))
        fixed = message_plan.fallback("x", picks, self.values)
        self.assertNotIn("javascript", json.dumps(fixed))

    def test_the_fallback_sends_every_pick_once_under_the_limit(self):
        # Guards: a briefing lost when the plan failed, or a fallback message Telegram refuses.
        picks = PICKS + [dict(PICKS[0], link="https://a.dev/long", line="word " * 2000, reason="why " * 2000)]
        sent = message_plan.fallback("x", picks, self.values)
        self.assertEqual(len(sent), len(picks) + 1)  # the header, then one per pick
        self.assertEqual(sent[0]["body"], self.auto["message_reply_hint"])
        for item, one in zip(picks, sent[1:]):
            self.assertEqual(one["link"], item["link"])
            self.assertEqual(sum(m["body"].count(item["link"]) for m in sent), 1)
            self.assertLessEqual(len(one["title"]) + 1 + len(one["body"]), self.auto["telegram_limit"])

    def test_the_fallback_uses_bold_safely(self):
        # Guards: the fixed messages showing stray stars or half-bold titles when a pick's own words hold stars or its
        # line is cut to fit.
        picks = PICKS + [dict(PICKS[0], link="https://a.dev/long", line="**big* " + "word " * 2000, reason="a ** b")]
        sent = message_plan.fallback("AI *news*", picks, self.values)
        self.assertEqual(sent[0]["title"], "**AI news: 4 picks**")
        self.assertEqual(sent[1]["title"], "**1/4 Claude Code adds plugins**")
        for one in sent:
            self.assertEqual((message_plan.marks(one["title"]), message_plan.marks(one["body"])), ("", ""))

    def test_a_failed_model_call_or_a_broken_file_falls_back(self):
        # Guards: no messages at all when the run's model call failed or it wrote broken JSON.
        missing = pathlib.Path(self.folder.name) / "messages.json"
        sent, why = message_plan.compose("x", PICKS, missing, self.values)
        self.assertEqual((len(sent), why.startswith("the run wrote no messages")), (len(PICKS) + 1, True))
        missing.write_text("[{not json", encoding="utf-8")
        sent, why = message_plan.compose("x", PICKS, missing, self.values)
        self.assertIn("could not be read", why)
        missing.write_text(json.dumps(mine()), encoding="utf-8")
        self.assertEqual(message_plan.compose("x", PICKS, missing, self.values)[1], "")

    def test_the_plan_sees_the_always_list_and_no_link(self):
        # Guards: a plan that says "always-list items first" with no way to tell them; a link the model could copy.
        view = message_plan.picks_view(PICKS, ["anthropic.com"])
        self.assertEqual([one["always_listed"] for one in view], [True, False, False])
        self.assertEqual([one["number"] for one in view], [1, 2, 3])
        self.assertNotIn("https://", json.dumps(view))

    def test_the_plan_in_force(self):
        # Guards: the person's own plan ignored, or an old brief's Message style no longer honoured.
        plans = self.auto["message_plans"]
        self.assertEqual(message_plan.plan_text({"plan": "One message.", "style": "digest"}, self.values), "One message.")
        self.assertEqual(message_plan.plan_text({"plan": "", "style": "digest"}, self.values), plans["digest"])
        self.assertIn("**What it is:**", plans["cards"])  # the format A example plan, bold labels

    def test_numbers_that_continue_across_messages_fail(self):
        # Guards: a Podcasts message showing "23.", "24.", "27." because the model copied the global pick numbers.
        picks = PICKS + [PICKS[0]]
        messages = [{"title": "Podcasts", "body": "2. a {2}\n3. b {3}\n4. c {4}", "picks": [2, 3, 4]},
                    {"title": "Talks", "body": "1. d {1}", "picks": [1]}]
        self.assertIn("item numbers are 2, 3, 4", self.failed(messages, picks))
        messages[0]["body"] = "1. a {2}\n2. b {3}\n3. c {4}"
        self.assertEqual(message_plan.check(messages, picks, self.values)[1], "")
        messages[0]["body"] = "**1. a**\nWhy {2}\n\n**2. b**\nWhy {3}\n\n**3. c**\nWhy {4}"
        self.assertEqual(message_plan.check(messages, picks, self.values)[1], "")

    def test_a_position_in_the_total_is_not_an_item_number(self):
        # Guards: the items plan's "3/10" title, or a year at a line start, refused as a wrong item number.
        self.assertEqual(message_plan.numbers_wrong("Why: you read PDFs\n{3}"), "")
        self.assertEqual(message_plan.numbers_wrong("3/3 Why: 2026 was big"), "")

    def test_the_run_is_told_the_numbers_restart_in_each_message(self):
        # Guards: a model never told that the visible number restarts at 1, so it copies the global pick numbers.
        said = message_plan.prompt("Cards.", [], "m.json", "send", self.values)
        for rule in ("restarts at 1 in every message", "only for its {n} link slot"):
            self.assertIn(rule, said)

    def test_the_run_is_told_the_marks(self):
        # Guards: a model never told that only bold is allowed, so its messages fail and every briefing falls back.
        said = message_plan.prompt("Cards.", [], "m.json", "send", self.values)
        for rule in ("blank line between items", "**double stars** only around a title or a label", "no other marks",
                     "write no web address"):
            self.assertIn(rule, said)


if __name__ == "__main__":
    unittest.main()
