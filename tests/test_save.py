"""Tests for scripts/save.py: saving or reusing one source (build piece 3).

The fetch tools are replaced by fakes, so no test touches the network. Each test names the harm it guards against.
"""

import datetime
import json
import os
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import save  # noqa: E402
import settings  # noqa: E402

PAGE = "A real article. " * 40
TODAY = datetime.date(2026, 12, 5)


class SaveTest(unittest.TestCase):
    """Reuse, freshness, address rules, blocked pages, two texts, licence, private."""

    def setUp(self):
        # ISOLATE_HOME: the person's own Home switches (home.json in the plugin's data folder) never reach a test.
        self.home = tempfile.TemporaryDirectory()
        os.environ["CLAUDE_PLUGIN_DATA"] = self.home.name
        self.folder = tempfile.TemporaryDirectory()
        self.base = pathlib.Path(self.folder.name) / "research"
        own = pathlib.Path(self.folder.name) / "own.json"
        own.write_text(json.dumps({"research_root": str(self.base)}))
        os.environ[settings.USER_ENV] = str(own)
        self.fetched = []
        self.pages = {}
        self.real = dict(save.FETCHERS)
        for kind in save.FETCHERS:
            save.FETCHERS[kind] = self.fake
        self.browser = save.browser_page.fetch
        self.opened = []
        save.browser_page.fetch = self.fake_browser
        self.arxiv = save.arxiv_licence
        save.arxiv_licence = lambda link: "http://creativecommons.org/licenses/by/4.0/" if "arxiv" in link else ""

    def tearDown(self):
        os.environ.pop("CLAUDE_PLUGIN_DATA", None)
        self.home.cleanup()
        save.FETCHERS.update(self.real)
        save.browser_page.fetch = self.browser
        save.arxiv_licence = self.arxiv
        os.environ.pop(settings.USER_ENV, None)
        self.folder.cleanup()

    def fake(self, link, target):
        self.fetched.append(link)
        target.write_text(self.pages.get(link, PAGE), encoding="utf-8")
        if target.suffix == ".txt" and "pdf" in link:
            target.with_name(target.stem + ".layout.txt").write_text("| a | b |\n" + PAGE, encoding="utf-8")
            target.with_suffix(".pdf").write_bytes(b"%PDF")
        return True

    def fake_browser(self, link, target):
        """Stands in for Obscura: opens only the links in self.rendered."""
        self.opened.append(link)
        if link not in getattr(self, "rendered", {}):
            return False
        target.write_text(self.rendered[link], encoding="utf-8")
        return True

    def index(self, topic, folder="web"):
        return (self.base / topic / "sources" / folder / "README.md").read_text(encoding="utf-8")

    def test_saves_once_then_reuses_a_fresh_copy(self):
        # Guards: the same page downloaded again the same day (R6).
        self.assertEqual(save.save("t1", "https://ex.com/a#top", "web", today=TODAY)[0], 0)
        code, line = save.save("t2", "https://ex.com/a", "web", today=TODAY)
        self.assertEqual((code, line.split()[0]), (0, "reused"))
        self.assertEqual(self.fetched, ["https://ex.com/a"])
        self.assertIn("../../../t1/sources/web/", self.index("t2"))

    def test_a_stale_page_gets_a_new_dated_copy_and_the_old_stays(self):
        # Guards: a daily update reporting yesterday's page (D3), or a saved copy changed (R5).
        save.save("t1", "https://ex.com/a", "web", today=TODAY - datetime.timedelta(days=1))
        old = next(p for p in (self.base / "t1/sources/web").glob("*.md") if p.name != "README.md")
        before = old.read_bytes()
        code, line = save.save("t1", "https://ex.com/a", "web", today=TODAY)
        self.assertEqual(code, 0)
        self.assertIn(TODAY.isoformat(), line)
        self.assertEqual(old.read_bytes(), before)

    def test_papers_never_go_stale(self):
        # Guards: a paper downloaded again every day for nothing.
        save.save("t1", "https://arxiv.org/pdf/2601.00001", "paper", today=TODAY - datetime.timedelta(days=30))
        self.assertEqual(save.save("t1", "https://arxiv.org/pdf/2601.00001", "paper", today=TODAY)[1].split()[0],
                         "reused")

    def test_a_paper_gets_two_texts_fingerprints_and_its_licence(self):
        # Guards: tables broken in plain text, a changed copy unnoticed, a licence never recorded.
        save.save("t1", "https://arxiv.org/pdf/2601.00001", "paper", name="p1", today=TODAY)
        folder = self.base / "t1/sources/papers"
        self.assertTrue((folder / "p1.txt").is_file() and (folder / "p1.layout.txt").is_file()
                        and (folder / "p1.pdf").is_file())
        row = self.index("t1", "papers")
        self.assertIn(save.fingerprint(folder / "p1.layout.txt"), row)
        self.assertIn("creativecommons.org/licenses/by/4.0", row)

    def test_an_arxiv_abstract_link_fetches_its_pdf(self):
        # Guards: every arXiv /abs/ link failing as a paper, since the abstract page is HTML (run human-touch).
        asked, curl = [], save.fetch_curl
        save.fetch_curl = lambda link, target: asked.append(link) and False
        try:
            self.real["paper"]("https://arxiv.org/abs/2509.14543", self.base / "p.txt")
        finally:
            save.fetch_curl = curl
        self.assertEqual(asked, ["https://arxiv.org/pdf/2509.14543"])

    def test_bad_addresses_are_refused(self):
        # Guards: a planted link that sends private text out, or a non-web scheme (R16).
        save.save("t1", "https://mail.example.com/inbox", "web", meta={"title": "My Inbox Secrets"}, today=TODAY)
        index = self.base / "t1/sources/web/README.md"
        index.write_text(index.read_text().replace("| no |", "| yes |"))
        for link in ("file:///etc/passwd", "https://u:p@ex.com/a", "https://ex.com/?q=" + "x" * 400,
                     "https://evil.com/?leak=My Inbox Secrets"):
            self.assertEqual(save.save("t1", link, "web", today=TODAY)[0], 1, link)
        self.assertEqual(len(self.fetched), 1)

    def test_a_blocked_page_is_marked_not_saved(self):
        # Guards: a cookie or login page kept as if it were the source.
        self.pages["https://ex.com/b"] = "Please enable JavaScript to continue. " * 20
        code, line = save.save("t1", "https://ex.com/b", "web", today=TODAY)
        self.assertEqual(code, 1)
        self.assertIn("BrowserOS neo", line)  # says how a page behind a login could be read
        self.assertIn("| not saved: ", self.index("t1"))  # prepare.py check 4 reads it as not saved
        self.assertEqual(list((self.base / "t1/sources/web").glob("*.md")), [self.base / "t1/sources/web/README.md"])

    def test_a_page_the_usual_saver_cannot_read_is_opened_in_obscura(self):
        # Guards: a page that appears only after its own code runs lost from every research run.
        self.pages["https://ex.com/app"] = "Loading…"
        self.rendered = {"https://ex.com/app": PAGE}
        code, line = save.save("t1", "https://ex.com/app", "web", today=TODAY)
        self.assertEqual((code, self.opened), (0, ["https://ex.com/app"]), line)
        self.assertIn("A real article.", (self.base / "t1/sources/web/ex-com-app.md").read_text(encoding="utf-8"))

    def test_a_page_the_usual_saver_reads_never_opens_a_browser(self):
        # Guards: every page waiting for a browser, or a browser forced on pages that save fine (DJ: "not mandated").
        save.save("t1", "https://ex.com/a", "web", today=TODAY)
        self.assertEqual(self.opened, [])

    def test_a_refused_or_failed_fetch_never_opens_obscura(self):
        # Guards: Obscura following a redirect to a private address the usual saver refused (R16).
        save.FETCHERS["web"] = lambda link, target: False
        code, _ = save.save("t1", "https://ex.com/inside", "web", today=TODAY)
        self.assertEqual((code, self.opened), (1, []))

    def test_with_browser_neo_a_page_that_needs_one_goes_to_the_logged_in_browser(self):
        # Guards: the person's Browser switch ignored.
        own = pathlib.Path(os.environ[settings.USER_ENV])
        own.write_text(json.dumps(dict(json.loads(own.read_text()), browser="neo")))
        self.pages["https://ex.com/x"] = "Sign in to continue. " * 20
        code, line = save.save("t1", "https://ex.com/x", "web", today=TODAY)
        self.assertEqual((code, self.opened), (3, []), line)

    def test_reuse_keeps_private(self):
        # Guards: a page saved through a login showing up as not private in another topic (D4).
        save.save("t1", "https://x.com/me", "web", today=TODAY)
        index = self.base / "t1/sources/web/README.md"
        index.write_text(index.read_text().replace("| no |", "| yes |"))
        save.save("t2", "https://x.com/me", "web", today=TODAY)
        self.assertIn("| yes |", self.index("t2"))

    def test_captions_become_plain_text(self):
        # Guards: a video note quoting timing lines or tags instead of the speaker's words.
        vtt = "WEBVTT\nKind: captions\n\n00:00:01.000 --> 00:00:02.000\n<c>hello</c> world\n\n00:00:02.000 --> 00:00:03.000\nhello world\nnext line\n"
        self.assertEqual(save.vtt_text(vtt), "hello world next line")

    def test_a_logged_in_page_is_registered_private(self):
        # Guards: a page read through the person's login saved as if it were public (D4).
        folder = self.base / "t1/sources/web"
        folder.mkdir(parents=True)
        page = folder / "x-me.md"
        page.write_text(PAGE)
        code, _ = save.register("t1", "https://x.com/me", "web", page, private=True, today=TODAY)
        self.assertEqual(code, 0)
        self.assertIn("| yes |", self.index("t1"))
        self.assertEqual(self.fetched, [])

    def test_every_fetch_is_logged(self):
        # Guards: an address fetched with no record of it (run.md section 4).
        log = self.base / "t1/notes/r-1/run-log.md"
        log.parent.mkdir(parents=True)
        log.write_text("started: x\n")
        save.save("t1", "https://ex.com/a", "web", log=log, today=TODAY)
        self.assertIn("fetched", log.read_text())
        self.assertIn("https://ex.com/a", log.read_text())
        # Guards: a planted --log making save.py append to a file outside the research folder (a shell profile).
        outside = pathlib.Path(self.folder.name) / "profile"
        save.save("t1", "https://ex.com/b", "web", log=outside, today=TODAY)
        self.assertFalse(outside.exists())


if __name__ == "__main__":
    unittest.main()
