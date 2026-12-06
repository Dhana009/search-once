"""Tests for scripts/message_style.py: how a briefing reaches the phone, per style.

Each test names the harm it guards.
"""

import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import message_style  # noqa: E402

PICKS = [{"line": "Claude Code adds plugins", "link": "https://a.dev/1", "category": "Anthropic", "reason": "new"},
         {"line": "Codex finds failures", "link": "https://b.dev/2", "category": "OpenAI", "reason": "useful"},
         {"line": "Claude Code adds hooks", "link": "https://a.dev/3", "category": "Anthropic", "reason": "new"}]


class MessageStyleTest(unittest.TestCase):
    def test_items_are_one_message_per_pick_with_a_link(self):
        # Guards: a briefing the person cannot reply to one item of from their phone.
        sent = message_style.compose("items", "x", PICKS, "/f.md")
        self.assertEqual(len(sent), 4)
        self.assertEqual(sent[1]["title"], "1/3 Claude Code adds plugins")
        self.assertIn("https://a.dev/1", sent[1]["body"])

    def test_no_message_carries_a_file_path_or_a_link_twice(self):
        # Guards: a path on the computer shown on the phone (it opens nothing), or the same link twice in a message.
        for style in ("items", "digest", "headlines"):
            for one in message_style.compose(style, "x", PICKS, "/Users/me/briefing.md"):
                self.assertEqual(one["url"], "")
                self.assertNotIn("/Users/me", one["title"] + one["body"])
                for pick in PICKS:
                    self.assertLessEqual((one["title"] + one["body"]).count(pick["link"]), 1)

    def test_digest_groups_by_kind_in_one_message(self):
        # Guards: the same kind of news scattered through a long list.
        sent = message_style.compose("digest", "x", PICKS, "/f.md")
        self.assertEqual(len(sent), 1)
        body = sent[0]["body"]
        self.assertLess(body.index("ANTHROPIC"), body.index("OPENAI"))
        self.assertEqual(body.count("ANTHROPIC"), 1)
        self.assertIn("2. Claude Code adds hooks", body)  # numbers follow the order shown

    def test_headlines_are_numbered_lines_and_links(self):
        # Guards: a headline without a link that cannot be opened from the phone.
        body = message_style.compose("headlines", "x", PICKS, "/f.md")[0]["body"]
        self.assertIn("2. Codex finds failures\nhttps://b.dev/2", body)

    def test_a_long_digest_stays_under_telegrams_limit(self):
        # Guards: Telegram refusing a message over 4096 characters, so nothing arrives.
        many = [dict(PICKS[0], link=f"https://a.dev/{n}", line="word " * 60) for n in range(40)]
        for style in ("digest", "headlines"):
            self.assertLess(len(message_style.compose(style, "x", many, "/f.md")[0]["body"]), 4000)


if __name__ == "__main__":
    unittest.main()
