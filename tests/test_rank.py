"""Tests for scripts/rank.py: the ranking of a briefing (design automations.md, section 4b), on fixed candidates.

Each test names the harm it guards.
"""

import datetime
import os
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import automation_brief  # noqa: E402
import rank  # noqa: E402
import settings  # noqa: E402

NOW = datetime.datetime(2026, 12, 6, 10, 0, tzinfo=datetime.timezone.utc)
CRITERIA = [{"name": "Fits", "weight": 3}, {"name": "Use", "weight": 2}]


def item(line, link, fits=2, use=2, category="tool", date="2026-12-06T09:00:00+00:00", reason="r"):
    return {"line": line, "link": link, "date": date, "category": category, "scores": {"Fits": fits, "Use": use},
            "reason": reason}


def brief(**changes):
    found = {"criteria": CRITERIA, "never": [], "count": 5, "minimum_score": 5.0, "most_per_category": 2}
    found.update(changes)
    return found


class RankTest(unittest.TestCase):
    """Few kept, the right ones, the same way every time."""

    def setUp(self):
        os.environ["CLAUDE_PLUGIN_DATA"] = tempfile.mkdtemp()
        self.values = settings.load()

    def tearDown(self):
        os.environ.pop("CLAUDE_PLUGIN_DATA", None)

    def run_rank(self, candidates, seen=(), **changes):
        return rank.rank(candidates, brief(**changes), set(seen), NOW, self.values)

    def test_score_is_weighted_on_ten(self):
        # Guards: a weight the person set having no effect on the order.
        merged = rank.merge([item("a", "https://a.dev", fits=2, use=0)])[0]
        self.assertEqual(rank.score(merged, CRITERIA, 2), 6.0)  # 3*2 of 10 → 6
        self.assertEqual(rank.score(dict(merged, scores={"fits": 9, "use": -3}), CRITERIA, 2), 6.0)  # clipped

    def test_the_same_link_from_two_sources_is_one_item(self):
        # Guards: one story sent twice in one briefing because two sources linked it.
        found = rank.merge([item("Tool X", "https://www.x.dev/tool/?utm_source=hn", use=0),
                            item("Tool X again", "http://x.dev/tool#top", use=2)])
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["sources"], 2)
        self.assertEqual(found[0]["scores"]["use"], 2)

    def test_seen_and_never_are_dropped_and_counted(self):
        # Guards: an item sent again (goal 3), or a banned topic in the briefing.
        result = self.run_rank([item("Old tool", "https://old.dev"), item("Startup raises funding", "https://f.dev"),
                                item("New tool", "https://new.dev")],
                               seen={rank.link_key("https://old.dev/")}, never=["funding, valuations"])
        self.assertEqual([p["link"] for p in result["picks"]], ["https://new.dev"])
        self.assertEqual((result["sent_before"], result["never"]), (1, 1))
        self.assertEqual(result["also"], [])

    def test_age_halves_the_score(self):
        # Guards: a week-old item outranking today's news forever.
        self.assertAlmostEqual(rank.aged(8, "2026-12-04T10:00:00+00:00", NOW, 48), 4.0)
        self.assertEqual(rank.aged(8, "not a date", NOW, 48), 8)
        self.assertEqual(rank.aged(8, "2026-12-07T10:00:00+00:00", NOW, 48), 8)

    def test_minimum_count_and_per_category(self):
        # Guards: padding with weak items, too many items, or one kind of news filling the briefing.
        candidates = [item(f"Model release {n}", f"https://m{n}.dev", category="model release") for n in range(4)]
        candidates += [item("Weak tool", "https://weak.dev", fits=1, use=0), item("Policy", "https://p.dev",
                                                                                   category="policy")]
        result = self.run_rank(candidates, count=3)
        kinds = [p["category"] for p in result["picks"]]
        self.assertEqual(len(result["picks"]), 3)
        self.assertEqual(kinds.count("model release"), 2)
        self.assertIn("policy", kinds)
        self.assertIn("https://weak.dev", [a["link"] for a in result["also"]])  # kept in Also seen, never lost
        self.assertEqual(len(result["picks"]) + len(result["also"]), 6)

    def test_an_always_listed_host_is_never_dropped(self):
        # Guards: a post from a source the person said to watch closely missing because it scored under the minimum.
        low = item("Anthropic post", "https://www.anthropic.com/news/x", fits=0, use=0)
        other = item("Other post", "https://example.com/y", fits=0, use=0)
        picked = rank.rank([low, other], brief(always=["anthropic.com"]), set(), NOW, self.values)
        self.assertEqual([p["link"] for p in picked["picks"]], ["https://www.anthropic.com/news/x"])
        self.assertEqual(len(rank.rank([low, other], brief(), set(), NOW, self.values)["picks"]), 0)

    def test_a_forced_low_score_is_marked_as_always_listed(self):
        # Guards: a 1/10 item sitting in the picks with no reason shown (2026-12-06 first run).
        low = item("Anthropic post", "https://www.anthropic.com/news/x", fits=0, use=0)
        good = item("Anthropic big", "https://www.anthropic.com/news/y", fits=2, use=2)
        picked = rank.rank([low, good], brief(always=["anthropic.com"]), set(), NOW, self.values)["picks"]
        self.assertEqual([p.get("always_listed") for p in picked if p["link"].endswith("/x")], [True])
        self.assertEqual([p.get("always_listed") for p in picked if p["link"].endswith("/y")], [False])

    def test_an_old_post_from_an_always_listed_host_is_not_forced(self):
        # Guards: the first run listing a lab's whole backlog as if it were new.
        old = item("Old Anthropic post", "https://anthropic.com/news/old", fits=0, use=0, date="2026-11-01T00:00:00+00:00")
        self.assertEqual(rank.rank([old], brief(always=["anthropic.com"]), set(), NOW, self.values)["picks"], [])

    def test_always_listed_items_may_pass_the_count_and_the_kind_limit(self):
        # Guards: the count or most-per-kind quietly hiding a lab post.
        posts = [item(f"Anthropic post {n}", f"https://anthropic.com/news/{n}", fits=0, use=0) for n in range(4)]
        picked = rank.rank(posts, brief(always=["anthropic.com"], count=2, most_per_category=1), set(), NOW, self.values)
        self.assertEqual(len(picked["picks"]), 4)

    def test_a_shortened_criterion_name_still_scores(self):
        # Guards: a trial where the model wrote "Fits" and "Use" for long criterion names and every item scored 0.
        short = {"line": "x", "link": "https://a.example/1", "date": "2026-12-06T09:00:00+00:00", "category": "t",
                 "scores": {"fits": 2, "use": 2}}
        criteria = [{"name": "Fits what you care about (Look for)", "weight": 3},
                    {"name": "You can use it, or it changes something you do", "weight": 2}]
        picked = rank.rank([short], brief(criteria=criteria), set(), NOW, self.values)
        self.assertGreater(picked["picks"][0]["score"], 8.0)

    def test_scores_that_match_no_criterion_fail_loudly(self):
        # Guards: a briefing of zero scores being delivered as if it were a ranking.
        odd = {"line": "x", "link": "https://a.example/1", "date": "2026-12-06", "category": "t",
               "scores": {"banana": 2}}
        with self.assertRaises(ValueError):
            rank.rank([odd], brief(), set(), NOW, self.values)

    def test_nothing_good_means_no_picks(self):
        # Guards: a notice sent on a slow day with nothing worth it.
        result = self.run_rank([item("Meh", "https://meh.dev", fits=1, use=0)])
        self.assertEqual(result["picks"], [])
        self.assertEqual(len(result["also"]), 1)

    def test_variety_beats_a_near_repeat(self):
        # Guards: two items about the same thing taking two of the few places.
        candidates = [item("Claude Code adds hooks for plugins", "https://a.dev", category="x"),
                      item("Claude Code adds hooks for plugins today", "https://b.dev", category="y"),
                      item("Browser agent library released", "https://c.dev", fits=2, use=1, category="z")]
        result = self.run_rank(candidates, count=2)
        self.assertEqual([p["link"] for p in result["picks"]], ["https://a.dev", "https://c.dev"])

    def test_same_input_any_order_same_result(self):
        # Guards: a briefing that changes with the order the model listed things in.
        candidates = [item(f"Thing {n}", f"https://t{n}.dev", fits=n % 3, use=2, category=f"k{n % 2}",
                           date=f"2026-12-0{1 + n % 5}T08:00:00+00:00") for n in range(9)]
        first = self.run_rank(list(candidates))
        second = self.run_rank(list(reversed(candidates)))
        self.assertEqual([p["link"] for p in first["picks"]], [p["link"] for p in second["picks"]])

    def test_ties_go_to_the_newer_item(self):
        # Guards: an older item winning a tie (the design's rule: a tie goes to the newer item).
        result = self.run_rank([item("Old thing", "https://o.dev", date="2026-12-06T08:00:00+00:00"),
                                item("New stuff", "https://n.dev", date="2026-12-06T09:00:00+00:00")], count=1,
                               )
        self.assertEqual(result["picks"][0]["link"], "https://n.dev")

    def test_the_ai_briefing_brief_ranks(self):
        # Guards: the brief's own criterion names not matching what the scoring reads.
        text = (settings.PLUGIN_ROOT / "skills/automations/brief-example-ai-briefing.md").read_text(encoding="utf-8")
        found = automation_brief.parse(text)
        full = {c["name"]: 2 for c in found["criteria"]}
        result = rank.rank([{"line": "A", "link": "https://a.dev", "scores": full, "category": "tool"}], found, set(),
                           NOW, self.values)
        self.assertEqual(result["picks"][0]["score"], 10)


if __name__ == "__main__":
    unittest.main()
