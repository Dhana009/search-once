"""Tests for scripts/apify.py: the last way to read a source, within its money caps, never showing the key.

Apify's API is replaced by a stand-in (apify._call), so no test spends money or touches the network. Each test names
the harm it guards.
"""

import contextlib
import io
import json
import os
import pathlib
import sys
import tempfile
import unittest
import unittest.mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import apify  # noqa: E402
import settings  # noqa: E402

KEY = "apify_api_" + "x" * 30
ROW = {"source": "LinkedIn agents", "link": "https://www.linkedin.com/", "way": "auto", "query": "AI agents",
       "actor": ""}


class FakeApify:
    """Answers the API calls apify.py makes; status_after lists the run's status at each look."""

    def __init__(self, used=0.39, statuses=("SUCCEEDED",), items=None, usage=0.012):
        self.used, self.statuses, self.items, self.usage = used, list(statuses), items, usage
        self.calls, self.cost_after = [], 0

    def __call__(self, method, path, token, query=None, body=None, timeout=90):
        self.calls.append((method, path, query, body))
        if path == "/users/me/limits":
            return {"current": {"monthlyUsageUsd": self.used}, "limits": {"maxMonthlyUsageUsd": 6}}
        if path.endswith("/abort"):
            self.statuses = ["ABORTED"]
            return {}
        if path.startswith("/datasets/"):
            return self.items if self.items is not None else [{"text": "post one"}, {"text": "post two"}]
        status = self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]
        looks = sum(1 for c in self.calls if c[1] == "/actor-runs/run1")
        late = self.usage if looks >= self.cost_after else 0  # Apify writes the cost a few seconds late
        return {"id": "run1", "status": status, "defaultDatasetId": "ds1", "usageTotalUsd": late}


class ApifyTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        here = pathlib.Path(self.tmp.name)
        self.key_file = here / "apify-key.txt"
        own = here / "own.json"
        own.write_text(json.dumps({"apify": {"key_file": str(self.key_file)},
                                   "automations": {"folder": str(here / "autos")}}), encoding="utf-8")
        os.environ[settings.USER_ENV] = str(own)
        os.environ["CLAUDE_PLUGIN_DATA"] = str(here / "data")
        self.spend = here / "autos" / "apify-spend.jsonl"

    def tearDown(self):
        os.environ.pop(settings.USER_ENV, None)
        os.environ.pop("CLAUDE_PLUGIN_DATA", None)
        self.tmp.cleanup()

    def with_key(self):
        self.key_file.write_text(KEY + "\n", encoding="utf-8")

    def read(self, fake, row=ROW, paid=True):
        with unittest.mock.patch.object(apify, "_call", side_effect=fake), \
                unittest.mock.patch.object(apify.time, "sleep"):
            return apify.read(row, "ai-briefing", paid)

    def test_no_key_skips_and_says_where_it_goes(self):
        # Guards: a run failing or guessing a key when the person has not added one, with no word on how to fix it.
        fake = FakeApify()
        text, why = self.read(fake)
        self.assertEqual(text, "")
        self.assertIn("no Apify key in", why)
        self.assertIn("apify-key.txt", why)
        self.assertEqual(fake.calls, [])

    def test_a_run_that_would_pass_the_months_cap_is_refused(self):
        # Guards: Apify spending past the person's monthly cap, charging their card after the free credit.
        self.with_key()
        fake = FakeApify(used=3.95)  # 3.95 + 0.10 > 4
        text, why = self.read(fake)
        self.assertEqual(text, "")
        self.assertIn("Apify budget", why)
        self.assertEqual([c[1] for c in fake.calls], ["/users/me/limits"])  # nothing started
        self.assertFalse(self.spend.exists())

    def test_a_run_has_its_cap_and_its_real_cost_is_logged(self):
        # Guards: a run with no charge cap, or spending nobody can see later (the hub's spend line reads this file).
        self.with_key()
        fake = FakeApify()
        fake.cost_after = 2  # the cost shows only on the second look after the run ended
        text, why = self.read(fake)
        self.assertEqual(why, "")
        self.assertIn("post one", text)
        method, path, query, body = fake.calls[1]
        self.assertEqual((method, path), ("POST", "/acts/harvestapi~linkedin-post-search/runs"))
        self.assertEqual(query["maxTotalChargeUsd"], "0.10")
        self.assertEqual(body, {"searchQueries": ["AI agents"], "maxPosts": 20})
        entry = json.loads(self.spend.read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual((entry["usd"], entry["actor"], entry["automation"]),
                         (0.012, "harvestapi/linkedin-post-search", "ai-briefing"))

    def test_a_slow_run_is_aborted_and_its_items_kept(self):
        # Guards: a slow actor (reddit-scraper-lite, 2026-12-06) holding the run forever or charging on after it.
        self.with_key()
        fake = FakeApify(statuses=("RUNNING",))
        ticks = iter(range(0, 10_000, 100))
        with unittest.mock.patch.object(apify, "_call", side_effect=fake):
            done = apify.run("trudax/reddit-scraper-lite", {}, KEY, 0.1, 3, clock=lambda: next(ticks), wait=120)
        self.assertIn("/actor-runs/run1/abort", [c[1] for c in fake.calls])
        self.assertTrue(done["status"].startswith("aborted"))
        self.assertEqual(len(done["items"]), 2)
        self.assertIn("aborted", self.spend.read_text(encoding="utf-8"))

    def test_the_key_is_never_shown(self):
        # Guards: the person's Apify key printed into a chat, a log or a briefing.
        self.with_key()
        out = io.StringIO()
        with unittest.mock.patch.object(apify, "_call", side_effect=FakeApify()), contextlib.redirect_stdout(out):
            apify.status()
            apify.main(["run", "apidojo/tweet-scraper", "--input", "{}"])
        self.assertNotIn(KEY, out.getvalue())
        self.assertNotIn(KEY, self.spend.read_text(encoding="utf-8"))
        error = unittest.mock.MagicMock(side_effect=apify.urllib.error.HTTPError("u", 401, "no", {}, None))
        with unittest.mock.patch.object(apify.urllib.request, "urlopen", error):
            with self.assertRaises(RuntimeError) as raised:
                apify._call("GET", "/users/me/limits", KEY)
        self.assertNotIn(KEY, str(raised.exception))

    def test_the_actor_by_site_and_the_pinned_actor(self):
        # Guards: X read with the LinkedIn actor (money spent for nothing), or a site matched by a look-alike host.
        self.assertEqual(apify.actor_for({"link": "https://x.com/search?q=a"}), "apidojo/tweet-scraper")
        self.assertEqual(apify.actor_for({"link": "https://x.company.com/"}), "")
        self.assertEqual(apify.actor_for({"link": "https://www.youtube.com/watch?v=abc"}),
                         "pintostudio/youtube-transcript-scraper")
        self.assertEqual(apify.actor_for({"link": "https://www.youtube.com/@channel"}), "")
        self.assertEqual(apify.actor_for({"link": "https://x.com/", "actor": "me/mine"}), "me/mine")
        self.assertIn("no input known", self.read(FakeApify(), dict(ROW, actor="me/mine"))[1])

    def test_check_runs_nothing_paid(self):
        # Guards: setup's access check spending the person's money before they approved a trial.
        self.with_key()
        fake = FakeApify()
        self.assertEqual(self.read(fake, paid=False), ("", ""))
        self.assertEqual([c[1] for c in fake.calls], ["/users/me/limits"])


if __name__ == "__main__":
    unittest.main()
