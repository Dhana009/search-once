"""Tests for scripts/route.py: each source read by the cheapest way that works, remembered, or skipped with why.

The four steps' readers are replaced by stand-ins, so no test touches the network or Apify. Each test names its harm.
"""

import datetime
import json
import os
import pathlib
import sys
import tempfile
import unittest
import unittest.mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import route  # noqa: E402
import settings  # noqa: E402

DAY = datetime.date(2026, 12, 6)
REAL = "A person explains how their agent reads pages and what it found. " * 10  # real text past min_real_chars


def row(source, link="https://a.dev/", way="auto", query="", actor=""):
    return {"source": source, "link": link, "way": way, "query": query, "actor": actor}


class RouteTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        here = pathlib.Path(self.tmp.name)
        own = here / "own.json"
        own.write_text(json.dumps({"automations": {"folder": str(here / "autos")}}), encoding="utf-8")
        os.environ[settings.USER_ENV] = str(own)
        os.environ["CLAUDE_PLUGIN_DATA"] = str(here / "data")
        self.run = here / "autos" / "a" / "runs" / "r1"
        self.works = {}  # step -> set of sources it can read
        self.tried = []
        for name, step in (("_plain", "web"), ("_obscura", "obscura")):
            patcher = unittest.mock.patch.object(route, name, side_effect=self.reader(step))
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = unittest.mock.patch.object(route.apify, "read", side_effect=self.apify)
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        os.environ.pop(settings.USER_ENV, None)
        os.environ.pop("CLAUDE_PLUGIN_DATA", None)
        self.tmp.cleanup()

    def reader(self, step):
        def read(link, target, *_):
            self.tried.append((step, link))
            if link in self.works.get(step, ()):
                target.write_text(REAL, encoding="utf-8")
                return ""
            return "the page is empty or too short"
        return read

    def apify(self, one, who, paid):
        self.tried.append(("apify", one["link"]))
        if one["link"] in self.works.get("apify", ()):
            return ("", "") if not paid else (REAL, "")
        return "", "no Apify key in ~/.config/search-once/apify-key.txt"

    def brief(self, *rows):
        return {"access": list(rows)}

    def test_auto_stops_at_the_first_free_step_that_works(self):
        # Guards: Apify money spent on a page a free plain read could have read.
        self.works = {"web": {"https://a.dev/"}, "apify": {"https://a.dev/"}}
        found = route.read_all("a", self.run, self.brief(row("A")), DAY)
        self.assertEqual(found[0]["route"], "web")
        self.assertEqual([t[0] for t in self.tried], ["web"])
        self.assertIn("A (web):", (self.run / route.SOURCES).read_text(encoding="utf-8"))

    def test_a_source_no_way_reads_is_skipped_with_each_why(self):
        # Guards: a source silently missing from the briefing, with no word of why or what to do.
        route.read_all("a", self.run, self.brief(row("Walled")), DAY)
        skipped = route.skipped(self.run)
        self.assertEqual(len(skipped), 1)
        for said in ("Walled", "plain read:", "Obscura:", "neo:", "Apify: no Apify key"):
            self.assertIn(said, skipped[0])

    def test_the_working_way_is_remembered_and_the_cheaper_ones_retried_weekly(self):
        # Guards: every run paying for Apify on a page that became free to read, or retrying every step every run.
        self.works = {"apify": {"https://a.dev/"}}
        route.read_all("a", self.run, self.brief(row("A")), DAY)
        self.assertEqual(route.remembered("a")["https://a.dev/"]["route"], "apify")
        self.tried.clear()
        route.read_all("a", self.run, self.brief(row("A")), DAY + datetime.timedelta(days=3))
        self.assertEqual([t[0] for t in self.tried], ["apify"])  # starts where it worked
        self.tried.clear()
        self.works = {"web": {"https://a.dev/"}}
        route.read_all("a", self.run, self.brief(row("A")), DAY + datetime.timedelta(days=7))
        self.assertEqual(self.tried[0][0], "web")  # a week on: the cheaper steps first
        self.assertEqual(route.remembered("a")["https://a.dev/"]["route"], "web")

    def test_a_pinned_way_is_the_only_one_tried(self):
        # Guards: a source the person pinned to Apify (LinkedIn "is a little sensitive") read some other way, or the
        # reverse: a web-only source spending Apify money.
        self.works = {"web": {"https://a.dev/"}}
        found = route.read_all("a", self.run, self.brief(row("A", way="apify"), row("B", way="web")), DAY)
        self.assertEqual([f["route"] for f in found], ["", "web"])
        self.assertEqual([t[0] for t in self.tried], ["apify", "web"])
        self.assertEqual(route.remembered("a"), {})  # a pinned way needs no memory

    def test_neo_only_in_a_run_that_may_use_it(self):
        # Guards: an unwatched run driving the signed-in browser for an automation that never named it.
        values = settings.load()
        values["automations"]["ways_now"].append("neo")
        def neo_reads(_, link, target):
            target.write_text(REAL, encoding="utf-8")
            return ""
        with unittest.mock.patch.object(route.settings, "load", return_value=values), \
                unittest.mock.patch.object(route.neo, "why_not", return_value=""), \
                unittest.mock.patch.object(route.neo_read.Reader, "read", neo_reads):  # neo connected and running
            found = route.read_all("a", self.run, self.brief(row("A")), DAY)
            self.assertIn("neo: not used by this automation", found[0]["why"])
            found = route.read_all("a", self.run, self.brief(row("A"), row("X", "https://x.com/", "neo")), DAY)
        self.assertEqual([f["route"] for f in found], ["neo", "neo"])
        self.assertIn("X (neo):", (self.run / route.SOURCES).read_text(encoding="utf-8"))

    def test_a_sign_in_site_skips_the_free_reads(self):
        # Guards: LinkedIn's sign-in page taken as the source's text (it passed as real text, 2026-12-06), so the
        # briefing reads a login wall and never reaches Apify.
        link = "https://www.linkedin.com/"
        self.works = {"web": {link}, "apify": {link}}
        found = route.read_all("a", self.run, self.brief(row("LinkedIn", link, query="AI agents")), DAY)
        self.assertEqual(found[0]["route"], "apify")
        self.assertEqual([t[0] for t in self.tried], ["apify"])

    def test_a_topic_with_no_link_is_searched(self):
        # Guards: a plain topic (a Query and no link) sent through page readers that have nothing to open.
        found = route.read_all("a", self.run, self.brief(row("Agents", link="", query="AI agent evals")), DAY)
        self.assertEqual(found[0]["route"], "search")
        self.assertEqual(self.tried, [])
        self.assertIn("AI agent evals", (self.run / route.SOURCES).read_text(encoding="utf-8"))

    def test_check_never_pays_and_never_remembers_an_unrun_apify(self):
        # Guards: setup's check spending money, or remembering Apify as working when it was never run.
        self.works = {"apify": {"https://a.dev/"}}
        found = route.check_all("a", self.brief(row("A")), DAY)
        self.assertEqual(found[0]["route"], "apify")
        self.assertEqual(route.remembered("a"), {})

    def test_obscura_counts_only_when_installed(self):
        # Guards: a run waiting on a browser the person never installed, or saying a page cannot be read when it can.
        unittest.mock.patch.stopall()
        with unittest.mock.patch.object(route.browser_page, "program", return_value=None):
            self.assertIn("not installed", route._obscura("https://a.dev/", pathlib.Path(self.tmp.name) / "x.md"))

    def test_a_long_page_is_cut_to_its_start(self):
        # Guards: a 280 KB page using the whole run's budget so the later sources are never read (2026-12-06 first run).
        path = pathlib.Path(self.tmp.name) / "long.md"
        path.write_text("\n".join(f"line {n}" for n in range(5000)), encoding="utf-8")
        self.assertTrue(route.trim(path, 1000))
        text = path.read_text(encoding="utf-8")
        self.assertLess(len(text), 1200)
        self.assertTrue(text.startswith("line 0\nline 1\n"))
        self.assertIn("[cut here:", text)
        self.assertFalse(route.trim(path, 100000))  # a short page is left alone


if __name__ == "__main__":
    unittest.main()
