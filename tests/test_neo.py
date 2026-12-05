"""Tests for BrowserOS neo in an unattended run: scripts/neo.py, neo_guard.py, and how a run gets neo.

No test opens a browser: neo's settings are a file in a temporary config folder, and "running" is a socket that
listens or not. Each test names the harm it guards.
"""

import contextlib
import io
import json
import os
import pathlib
import socket
import sys
import tempfile
import unittest
import unittest.mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import automation_run  # noqa: E402
import neo  # noqa: E402
import neo_guard  # noqa: E402
import route  # noqa: E402
import settings  # noqa: E402

BRIEF = {"access": [{"source": "X", "link": "https://x.com/home", "way": "neo", "query": "", "actor": ""},
                    {"source": "xAI news", "link": "https://www.x.ai/news", "way": "auto", "query": "", "actor": ""}],
         "ceiling": 300000}


def call(tool, **given):
    return {"tool_name": "mcp__browseros-neo__" + tool, "tool_input": given, "session_id": "s1"}


class NeoTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.here = pathlib.Path(self.tmp.name)
        tempfile.tempdir = self.tmp.name  # the run's own-tab record goes here, not into the real temp folder
        self.addCleanup(setattr, tempfile, "tempdir", None)
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.here / "claude")
        os.environ["CLAUDE_PLUGIN_DATA"] = str(self.here / "data")
        own = self.here / "own.json"
        own.write_text(json.dumps({"automations": {"folder": str(self.here / "autos")}}), encoding="utf-8")
        os.environ[settings.USER_ENV] = str(own)
        self.listener = socket.socket()
        self.listener.bind(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]

    def tearDown(self):
        self.listener.close()
        for name in ("CLAUDE_CONFIG_DIR", "CLAUDE_PLUGIN_DATA", settings.USER_ENV, neo.SITES_ENV):
            os.environ.pop(name, None)
        self.tmp.cleanup()

    def connect(self, listening=True):
        """neo in the person's Claude Code settings, answering or not."""
        folder = self.here / "claude"
        folder.mkdir(exist_ok=True)
        (folder / ".claude.json").write_text(json.dumps({"mcpServers": {"browseros-neo": {
            "type": "http", "url": f"http://127.0.0.1:{self.port}/mcp"}}}), encoding="utf-8")
        if listening:
            self.listener.listen(16)

    def guard(self, one: dict, sites=("x.com", "x.ai")):
        os.environ[neo.SITES_ENV] = json.dumps(list(sites))
        err = io.StringIO()
        with unittest.mock.patch.object(sys, "stdin", io.StringIO(json.dumps(one))), contextlib.redirect_stderr(err):
            return neo_guard.main(), err.getvalue()

    def opened(self):
        """The run's tabs-new call answered with page 1, as the PostToolUse hook sees it: page 1 is then the run's own."""
        self.guard({**call("tabs", action="new"), "hook_event_name": "PostToolUse", "tool_response": {"text": "Page ID: 1"}})

    def test_the_guard_lets_a_run_read_only_the_sites_its_brief_names(self):
        # Guards: a planted line in a page sending the signed-in browser to another site (decision 6).
        self.opened()
        self.assertEqual(self.guard(call("navigate", page=1, url="https://x.com/home"))[0], 0)
        self.assertEqual(self.guard(call("tabs", action="new", url="https://news.x.ai/a"))[0], 0)  # a subdomain
        code, why = self.guard(call("navigate", page=1, url="https://evil.example/steal"))
        self.assertEqual(code, 2)
        self.assertIn("does not name evil.example", why)
        self.assertEqual(self.guard(call("navigate", page=1, url="https://x.com.evil.example/"))[0], 2)
        self.assertEqual(self.guard(call("navigate", page=1, url="javascript:alert(1)"))[0], 2)

    def test_the_guard_refuses_every_tool_that_acts(self):
        # Guards: an unwatched run clicking, typing, filling, running page code or closing the person's tabs.
        for tool in ("act", "evaluate_in_page", "run", "credentials", "payment_cards", "upload", "download"):
            with self.subTest(tool=tool):
                self.assertEqual(self.guard(call(tool, page=1))[0], 2)
        self.assertEqual(self.guard(call("tabs", action="close", page=3))[0], 2)
        self.opened()
        self.assertEqual(self.guard(call("snapshot", page=1))[0], 0)
        # Also guards: loading a page in, or reading, the person's own tabs (mail, banking, unsaved work).
        for tool in ("navigate", "read", "snapshot", "screenshot"):
            self.assertEqual(self.guard(call(tool, page=2, url="https://x.com/home"))[0], 2)  # the person's tab
            self.assertEqual(self.guard(call(tool))[0], 2)  # no page named
        self.assertEqual(self.guard(call("tabs", action="list"))[0], 2)

    def test_the_guard_leaves_a_persons_own_session_alone(self):
        # Guards: the person's own neo work (no automation) refused by a guard meant for unwatched runs.
        os.environ.pop(neo.SITES_ENV, None)
        with unittest.mock.patch.object(sys, "stdin", io.StringIO(json.dumps(call("act", page=1)))):
            self.assertEqual(neo_guard.main(), 0)

    def test_a_run_gets_neo_alone_and_only_its_reading_tools(self):
        # Guards: a run with neo getting every MCP server the person has, or neo's acting tools.
        self.connect()
        out = automation_run.run_folder("a", "r1")
        out.mkdir(parents=True)
        command = automation_run.command("a", "r1", "s", BRIEF, with_neo=True)
        self.assertIn("--strict-mcp-config", command)
        config = json.loads(pathlib.Path(command[command.index("--mcp-config") + 1]).read_text(encoding="utf-8"))
        self.assertEqual(list(config["mcpServers"]), ["browseros-neo"])
        tools = command[command.index("--allowedTools") + 1].split(",")
        given = sorted(t for t in tools if t.startswith("mcp__"))
        self.assertEqual(given, sorted("mcp__browseros-neo__" + t for t in
                                       ("tabs", "navigate", "read", "snapshot", "screenshot")))
        self.assertIn("signed in", command[2])  # the account is checked before an account page is read
        plain = automation_run.command("a", "r1", "s", BRIEF, with_neo=False)
        self.assertNotIn("--mcp-config", plain)
        self.assertFalse([t for t in plain[plain.index("--allowedTools") + 1].split(",") if t.startswith("mcp__")])
        self.assertEqual(json.loads(neo.run_env(BRIEF)[neo.SITES_ENV]), ["x.com", "x.ai"])

    def test_neo_not_running_skips_its_sources_and_says_so(self):
        # Guards: a run waiting on a closed browser, or the briefing silently missing X.
        self.connect(listening=False)
        self.listener.close()
        found = route.read_all("a", automation_run.run_folder("a", "r2"), BRIEF)
        self.assertEqual(found[0]["route"], "")
        self.assertIn("neo: not running", found[0]["why"])
        self.listener = socket.socket()
        self.listener.bind(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]
        self.connect()
        with unittest.mock.patch.object(route, "_plain", return_value="too short"), \
                unittest.mock.patch.object(route, "_obscura", return_value="not installed"):
            found = route.read_all("a", automation_run.run_folder("a", "r3"), BRIEF)
        self.assertEqual([f["route"] for f in found], ["neo", "neo"])  # auto falls to neo in a run that may use it


if __name__ == "__main__":
    unittest.main()
