"""Tests for scripts/search_proof.py: the hook that writes proof of real searches into open run logs.

Each test names the harm it guards against.
"""

import contextlib
import datetime
import io
import json
import os
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import runlog  # noqa: E402
import search_proof  # noqa: E402
import settings  # noqa: E402

NOW = datetime.datetime(2026, 12, 5, 10, 0)
LATER = NOW + datetime.timedelta(minutes=5)


class SearchProofTest(unittest.TestCase):
    """Which calls count as searches, which runs get the line, and that it never blocks a call."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.base = pathlib.Path(self.folder.name) / "research"
        own = pathlib.Path(self.folder.name) / "own.json"
        own.write_text(json.dumps({"research_root": str(self.base)}))
        os.environ[settings.USER_ENV] = str(own)
        self.brief = pathlib.Path(self.folder.name) / "brief.md"
        self.brief.write_text((settings.PLUGIN_ROOT / "skills/research/brief-example-good.md").read_text())
        with contextlib.redirect_stdout(io.StringIO()) as out:
            runlog.start("t", "r", str(self.brief), "timer", depth="light", now=NOW)
        self.run = out.getvalue().strip()
        self.log = runlog.log_path("t", self.run)
        # The skill's command form: both paths quoted, since they can hold spaces.
        search_proof.record({"tool_name": "Bash", "session_id": "s1", "tool_response": {"stdout": self.run},
                             "tool_input": {"command": '"/da ta/venv/bin/python" "/plug in/scripts/runlog.py" start t r'
                                                       ' --brief b'}}, now=NOW)

    def tearDown(self):
        os.environ.pop(settings.USER_ENV, None)
        self.folder.cleanup()

    def test_a_web_search_is_recorded_in_the_open_run(self):
        # Guards: a real search leaving no proof the end check can see.
        self.assertEqual(search_proof.record({"tool_name": "WebSearch", "session_id": "s1",
                                              "tool_input": {"query": "trafilatura"}}, now=LATER), 1)
        self.assertIn("- search call 2026-12-05T10:05:00 WebSearch: trafilatura", self.log.read_text())
        # Guards: a search by a parallel session or run counted as proof for this run.
        other = {"tool_name": "WebSearch", "session_id": "s2", "tool_input": {"query": "x"}}
        self.assertEqual(search_proof.record(other, now=LATER), 0)

    def test_a_search_api_call_counts_and_a_plain_command_does_not(self):
        # Guards: arXiv searches not counted, or any command naming an API (a note, an echo) passing as a search.
        call = lambda tool, **given: {"tool_name": tool, "session_id": "s1", "tool_input": given}  # noqa: E731
        url = "https://export.arxiv.org/api/query?search_query=x"
        self.assertEqual(search_proof.record(call("Bash", command=f"curl -s {url}"), now=LATER), 1)
        self.assertEqual(search_proof.record(call("WebFetch", url=url), now=LATER), 1)
        for command in ("python3 save.py t https://arxiv.org/abs/1", f"python3 runlog.py note t r {url}", f"echo {url}"):
            self.assertEqual(search_proof.record(call("Bash", command=command), now=LATER), 0)
        self.assertEqual(self.log.read_text().count("search call"), 2)

    def test_an_ended_or_old_run_gets_no_line(self):
        # Guards: searches from later work being counted for a run that already ended or was left open long ago.
        with contextlib.redirect_stdout(io.StringIO()):
            runlog.end("t", self.run, "stopped", "test")
        search = {"tool_name": "WebSearch", "session_id": "s1", "tool_input": {"query": "x"}}
        self.assertEqual(search_proof.record(search, now=LATER), 0)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            runlog.start("t", "s", str(self.brief), "timer", depth="light", now=NOW)
        search_proof.record({"tool_name": "Bash", "session_id": "s1", "tool_response": {"stdout": out.getvalue().strip()},
                             "tool_input": {"command": '"/p y/python" "/plug in/scripts/runlog.py" start t s --brief b'}}, now=NOW)
        far = NOW + datetime.timedelta(minutes=181)
        self.assertEqual(search_proof.record(search, now=far), 0)

    def test_bad_input_never_blocks_the_call(self):
        # Guards: the hook failing and stopping the agent's tool call.
        sys.stdin = io.StringIO("not json")
        try:
            self.assertEqual(search_proof.main(), 0)
        finally:
            sys.stdin = sys.__stdin__


if __name__ == "__main__":
    unittest.main()
