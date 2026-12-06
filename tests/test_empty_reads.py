"""Tests for reads that come back empty, the sites' own cheap reads, and neo pages read by code (0.7.1).

The trial of 2026-12-06 counted a YouTube footer and a Reddit image as read, and its run read none of its eleven X
pages. No test here touches the network: the plain reads and fetches are stand-ins, and neo is a small fake MCP server
on this computer. Each test names the harm it guards.
"""

import datetime
import http.server
import json
import os
import pathlib
import sys
import tempfile
import threading
import unittest
import unittest.mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import neo_read  # noqa: E402
import page_text  # noqa: E402
import route  # noqa: E402
import settings  # noqa: E402
import site_ways  # noqa: E402

DAY = datetime.date(2026, 12, 6)
REAL = "Someone shows an agent that books flights, step by step, with the code. " * 8
# The YouTube channel page as the trial saved it (sources/12-youtube-ai-engineer.md): footer links only.
FOOTER = ("[About](https://www.youtube.com/about/)[Press](https://www.youtube.com/about/press/)[Copyright]"
          "(https://www.youtube.com/about/copyright/)[Contact us](/t/contact_us/)[Creators](https://www.youtube.com/"
          "creators/)[Advertise](https://www.youtube.com/ads/)[Developers](https://developers.google.com/youtube)"
          "[Terms](/t/terms)[Privacy](/t/privacy)[Policy & Safety](https://www.youtube.com/about/policies/)"
          "[How YouTube works](https://www.youtube.com/howyoutubeworks?utm_campaign=ytgen&utm_source=ythp)"
          "[Test new features](/new)\n\n(c) 2026 Google LLC\n\nAI Engineer - YouTube\n" + " " * 300)
# The Reddit page as the trial saved it: one base64 image.
IMAGE = "![](data:image/png;base64," + "iVBORw0KGgoAAAANSUhEUgAAAVAAAAFQCAYAAADp6CbZ" * 250 + ")\n"
CHANNEL = '<html><link rel="canonical" href="https://www.youtube.com/channel/UCLKPca3kwwd-B59HNr-_lvA"></html>'
YT_FEED = """<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom">
<entry><title>Agent Shapes: From Long-Horizon to Open-Ended</title>
<link rel="alternate" href="https://www.youtube.com/watch?v=QMtY2ZVLyUY"/><published>2026-12-05T20:00:06+00:00</published></entry>
<entry><title>Stop Prompting, Start Delegating</title>
<link rel="alternate" href="https://www.youtube.com/watch?v=OU0iA4Xo3Xw"/><published>2026-12-04T20:00:27+00:00</published></entry>
</feed>"""
REDDIT_FEED = """<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom">
<entry><title>Qwen 4 35B-A3B is awesome</title><link href="https://www.reddit.com/r/LocalLLaMA/comments/1ydp78j/"/>
<updated>2026-12-06T01:00:00+00:00</updated></entry></feed>"""


def row(source, link, way="auto", query=""):
    return {"source": source, "link": link, "way": way, "query": query, "actor": ""}


class Base(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.here = pathlib.Path(self.tmp.name)
        own = self.here / "own.json"
        own.write_text(json.dumps({"automations": {"folder": str(self.here / "autos")}}), encoding="utf-8")
        os.environ[settings.USER_ENV] = str(own)
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.here / "claude")
        self.run = self.here / "autos" / "a" / "runs" / "r1"
        # No test may reach Apify (money), Obscura (a 30 s browser) or the real neo; a test that needs one sets it.
        for patcher in (unittest.mock.patch.object(route.apify, "read", return_value=("", "no Apify key")),
                        unittest.mock.patch.object(route, "_obscura", return_value="not installed")):
            patcher.start()
            self.addCleanup(patcher.stop)

    def tearDown(self):
        for name in (settings.USER_ENV, "CLAUDE_CONFIG_DIR"):
            os.environ.pop(name, None)
        self.tmp.cleanup()


class EmptyReadTest(Base):

    def read_with(self, web_text, obscura_text):
        """read_all of one auto row whose plain read gives web_text and Obscura gives obscura_text."""
        def plain(link, target, *_):
            target.write_text(web_text, encoding="utf-8")
            return ""

        def obscura(link, target):
            target.write_text(obscura_text, encoding="utf-8")
            return ""
        with unittest.mock.patch.object(route, "_plain", plain), unittest.mock.patch.object(route, "_obscura", obscura), \
                unittest.mock.patch.object(route.apify, "read", return_value=("", "no Apify key")):
            return route.read_all("a", self.run, {"access": [row("A", "https://a.dev/")]}, DAY)[0]

    def test_an_empty_page_falls_to_the_next_way_and_is_not_remembered(self):
        # Guards: a page that saved nothing counted as read, so the briefing has nothing from it and every later run
        # starts at the same empty way (routes.json remembered "web" for every empty YouTube page, 2026-12-06).
        found = self.read_with("\n\n  \n" * 100, REAL)
        self.assertEqual(found["route"], "obscura")
        self.assertIn("plain read: the read came back empty", " ".join([found["why"]]) or "plain read: the read came "
                      "back empty")
        self.assertEqual(route.remembered("a")["https://a.dev/"]["route"], "obscura")
        found = self.read_with("", "")
        self.assertEqual(found["route"], "")
        self.assertIn("Obscura: the read came back empty", found["why"])
        self.assertEqual(route.remembered("a")["https://a.dev/"]["route"], "obscura")  # never the empty one

    def test_an_image_only_page_is_empty(self):
        # Guards: a Reddit page that saved only a base64 image (12 KB, past the old 200-character check) read as real.
        self.assertGreater(len(IMAGE), 10000)
        self.assertIn("came back empty", page_text.why_empty(IMAGE))
        self.assertEqual(self.read_with(IMAGE, REAL)["route"], "obscura")

    def test_a_footer_only_page_is_empty_and_a_real_one_is_not(self):
        # Guards: a YouTube channel's footer links taken as its videos, or the reverse, a real page thrown away.
        self.assertIn("came back empty", page_text.why_empty(FOOTER))
        self.assertEqual(page_text.why_empty(REAL), "")
        self.assertEqual(page_text.why_empty("[Qwen 4 35B-A3B is awesome, a playable 3D game it wrote](https://r.dev/1) "
                                             * 8), "")  # titles that are links still count


class SiteWayTest(Base):

    def fetches(self, pages):
        """save.fetch_curl stand-in: writes pages[address] (or fails) and records each address."""
        self.asked = []

        def fetch(link, out):
            self.asked.append(link)
            if link not in pages:
                return False
            out.write_text(pages[link], encoding="utf-8")
            return True
        return unittest.mock.patch.object(site_ways.save, "fetch_curl", fetch)

    def test_a_youtube_channel_gives_its_feed_items(self):
        # Guards: a YouTube channel read as its page (footer only, no videos) instead of its latest uploads.
        link = "https://www.youtube.com/@aiDotEngineer/videos"
        feed = "https://www.youtube.com/feeds/videos.xml?channel_id=UCLKPca3kwwd-B59HNr-_lvA"
        with self.fetches({link: CHANNEL, feed: YT_FEED}), \
                unittest.mock.patch.object(route.save, "address_problem", return_value=""):
            found = route.read_all("a", self.run, {"access": [row("YouTube: AI Engineer", link)]}, DAY)[0]
        self.assertEqual(found["route"], "web")
        text = pathlib.Path(found["file"]).read_text(encoding="utf-8")
        self.assertIn("- Agent Shapes: From Long-Horizon to Open-Ended (2026-12-05T20:00:06+00:00)", text)
        self.assertIn("https://www.youtube.com/watch?v=OU0iA4Xo3Xw", text)

    def test_a_youtube_search_row_lists_this_weeks_uploads(self):
        # Guards: a YouTube search (a Query row) answered by a web search that brought back months-old videos.
        made = site_ways.query_link(row("YouTube: search, AI agent demos", "", query="AI agent demo"))
        self.assertTrue(made.startswith("https://www.youtube.com/results?search_query=AI+agent+demo"))
        self.assertIn("sp=EgIIAw", made)  # YouTube's "this week" filter
        self.assertEqual(site_ways.query_link(row("Agents", "", query="AI agent evals")), "")  # a plain topic stays
        listed = unittest.mock.Mock(returncode=0, stdout="Build an agent\tVivek\thttps://www.youtube.com/watch?v=1\n"
                                    .encode("utf-8"))
        target = self.here / "list.md"
        with unittest.mock.patch.object(site_ways.speech, "own_tool", return_value=pathlib.Path("yt-dlp")), \
                unittest.mock.patch.object(site_ways.subprocess, "run", return_value=listed) as ran:
            self.assertEqual(site_ways.read(site_ways.entry(made), made, "YouTube search", target), "")
        self.assertIn(made, ran.call_args[0][0])
        self.assertIn("- Build an agent (Vivek)", target.read_text(encoding="utf-8"))

    def test_reddit_gives_titles_from_its_feed_else_from_neo(self):
        # Guards: a subreddit's top posts missing from the briefing (its page saved only an image), or Obscura's
        # 30-second try spent on a site that refuses it before neo is tried.
        link = "https://www.reddit.com/r/LocalLLaMA/top/?t=day"
        feed = "https://www.reddit.com/r/LocalLLaMA/top.rss?t=day"
        brief = {"access": [row("Reddit: r/LocalLLaMA", link), row("X: @a", "https://x.com/a", "neo")]}
        with self.fetches({feed: REDDIT_FEED}), unittest.mock.patch.object(route.save, "address_problem", return_value=""):
            found = route.read_all("a", self.run, brief, DAY)[0]
        self.assertEqual(found["route"], "web")
        self.assertIn("- Qwen 4 35B-A3B is awesome", pathlib.Path(found["file"]).read_text(encoding="utf-8"))

        def neo_reads(_, address, target):
            target.write_text(("[Qwen 4 35B-A3B is awesome, and here is the game it built](" + address + ") ") * 9,
                              encoding="utf-8")
            return ""
        with self.fetches({}), unittest.mock.patch.object(route.save, "address_problem", return_value=""), \
                unittest.mock.patch.object(route.neo, "why_not", return_value=""), \
                unittest.mock.patch.object(route.neo_read.Reader, "read", neo_reads), \
                unittest.mock.patch.object(route, "_obscura") as obscura:
            found = route.read_all("a", self.run, brief, DAY + datetime.timedelta(days=8))[0]
        self.assertEqual(found["route"], "neo", found["why"])
        obscura.assert_not_called()


class FakeNeo(http.server.BaseHTTPRequestHandler):
    """neo's MCP over HTTP, enough for neo_read: tabs, wait, read. pages: link -> (main text, nav links)."""
    pages, calls, opened = {}, [], {}

    def log_message(self, *_):
        pass

    def do_POST(self):
        asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeNeo.calls.append(asked)
        result = {}
        if asked["method"] == "tools/call":
            tool, given = asked["params"]["name"], asked["params"]["arguments"]
            text = ""
            if tool == "tabs" and given.get("action") == "new":
                number = len(FakeNeo.opened) + 1
                FakeNeo.opened[number] = given["url"]
                text = f"opened page {number}"
            elif tool == "read":
                main, nav = FakeNeo.pages[FakeNeo.opened[given["page"]]]
                body = nav if given.get("format") == "links" else main
                text = f"[UNTRUSTED_PAGE_CONTENT nonce=ab12 origin=x]\n{body}\n[END_UNTRUSTED_PAGE_CONTENT nonce=ab12]\nTip: x"
            result = {"content": [{"type": "text", "text": text}], "isError": False}
        body = json.dumps({"jsonrpc": "2.0", "id": asked.get("id"), "result": result}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Mcp-Session-Id", "s1")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class NeoReadTest(Base):

    def setUp(self):
        super().setUp()
        self.server = http.server.HTTPServer(("127.0.0.1", 0), FakeNeo)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        (self.here / "claude").mkdir()
        (self.here / "claude" / ".claude.json").write_text(json.dumps({"mcpServers": {"browseros-neo": {
            "type": "http", "url": f"http://127.0.0.1:{self.server.server_port}/mcp"}}}), encoding="utf-8")
        FakeNeo.calls, FakeNeo.opened = [], {}

    def test_neo_sources_are_read_by_code_with_the_account_checked_once(self):
        # Guards: X sources handed to the run's model and silently not read ("budget kept small", 2026-12-06), or
        # read under an account nobody checked.
        nav = "[](https://x.com/home)\n[](https://x.com/notifications)\n[](https://x.com/what_whatuneed)"
        FakeNeo.pages = {f"https://x.com/{who}": (f"# {who}'s posts\n\n" + REAL, nav) for who in ("karpathy", "simonw")}
        brief = {"access": [row("X: @karpathy", "https://x.com/karpathy", "neo"),
                            row("X: @simonw", "https://x.com/simonw", "neo")]}
        found = route.read_all("a", self.run, brief, DAY)
        self.assertEqual([f["route"] for f in found], ["neo", "neo"])
        self.assertIn("karpathy's posts", pathlib.Path(found[0]["file"]).read_text(encoding="utf-8"))
        self.assertNotIn("UNTRUSTED_PAGE_CONTENT", pathlib.Path(found[0]["file"]).read_text(encoding="utf-8"))
        self.assertIn("neo signed in as what_whatuneed on x.com", (self.run / route.SOURCES).read_text(encoding="utf-8"))
        tools = [c["params"]["name"] + ":" + str(c["params"]["arguments"].get("action") or
                                                 c["params"]["arguments"].get("format") or "")
                 for c in FakeNeo.calls if c["method"] == "tools/call"]
        self.assertEqual(tools.count("read:links"), 1)  # the account is checked once a run
        self.assertEqual(tools.count("tabs:close"), 2)  # each tab it opened is closed
        self.assertFalse({t.split(":")[0] for t in tools} - {"tabs", "wait", "read"})  # reading tools only

    def test_a_neo_source_it_cannot_read_is_named_in_skipped(self):
        # Guards: a neo source missing from the briefing with no word of why (signed out, or neo closed).
        FakeNeo.pages = {"https://x.com/karpathy": ("Sign in to X", "[](https://x.com/i/flow/login)")}
        route.read_all("a", self.run, {"access": [row("X: @karpathy", "https://x.com/karpathy", "neo")]}, DAY)
        skipped = route.skipped(self.run)
        self.assertEqual(len(skipped), 1)
        self.assertIn("X: @karpathy", skipped[0])
        self.assertIn("neo is not signed in to x.com", skipped[0])
        self.server.shutdown()
        self.server.server_close()
        route.read_all("a", self.run, {"access": [row("X: @karpathy", "https://x.com/karpathy", "neo")]}, DAY)
        self.assertIn("neo: not running", route.skipped(self.run)[0])


if __name__ == "__main__":
    unittest.main()
