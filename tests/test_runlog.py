"""Tests for scripts/runlog.py: the run log and the cost caps (build pieces 4 and 5).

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


class RunlogTest(unittest.TestCase):
    """Refusals, the run ceiling, the reading share, the daily cap, the end line."""

    def setUp(self):
        # ISOLATE_HOME: the person's own Home switches (home.json in the plugin's data folder) never reach a test.
        self.home = tempfile.TemporaryDirectory()
        os.environ["CLAUDE_PLUGIN_DATA"] = self.home.name
        self.folder = tempfile.TemporaryDirectory()
        self.base = pathlib.Path(self.folder.name) / "research"
        own = pathlib.Path(self.folder.name) / "own.json"
        # The tests' own ceilings, so a change to the shipped defaults does not change what they prove.
        own.write_text(json.dumps({"research_root": str(self.base), "daily_cap_tokens": 2000000,
                                   "depths": {"light": {"token_ceiling": 400000},
                                              "medium": {"token_ceiling": 1500000}}}))
        os.environ[settings.USER_ENV] = str(own)
        good = (settings.PLUGIN_ROOT / "skills/research/brief-example-good.md").read_text()
        self.brief = pathlib.Path(self.folder.name) / "brief.md"
        self.brief.write_text(good.replace("medium", "light", 1) if "## Depth\n\nmedium" in good else good)

    def tearDown(self):
        os.environ.pop("CLAUDE_PLUGIN_DATA", None)
        self.home.cleanup()
        os.environ.pop(settings.USER_ENV, None)
        self.folder.cleanup()

    def searched(self, run, map_note=True):
        # Notes every search step the test brief asks for: one per question, the map and the last look.
        import re
        questions = runlog.brief_gate.parts(self.brief.read_text()).get("Questions", "")
        later = NOW + datetime.timedelta(minutes=1)
        search_proof.record({"tool_name": "Bash", "session_id": "s1", "tool_response": {"stdout": run},
                             "tool_input": {"command": "python3 runlog.py start t r"}}, now=later)
        for qid in sorted(set(re.findall(r"\bQ\d+\b", questions))):
            search_proof.record({"tool_name": "WebSearch", "session_id": "s1",
                                 "tool_input": {"query": f"{qid} words"}}, now=later)
            runlog.note("t", run, f"searched: {qid} route 1 · 8 results · 3 new")
        search_proof.record({"tool_name": "WebSearch", "session_id": "s1", "tool_input": {"query": "last look"}},
                            now=later)
        if map_note:
            runlog.note("t", run, "map: newer comparison · none newer")
        runlog.note("t", run, "last look: Hacker News, Reddit · 2 new")

    def legacy(self, run):
        # A log from before 0.4.2, counted from the totals it is given (the rules for the ceiling, the reading share
        # and the day are the same either way).
        log = runlog.log_path("t", run)
        log.write_text(log.read_text().replace(runlog.COUNT_LINE + "\n", runlog.LEGACY_LINE + "\n"))
        return run

    def quiet(self, call, *args, **kwargs):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = call(*args, **kwargs)
        return code, out.getvalue().strip()

    def test_an_unapproved_brief_is_refused_and_logged(self):
        # Guards: a timer run researching a brief nobody approved (R2, R3).
        bad = pathlib.Path(self.folder.name) / "bad.md"
        bad.write_text((settings.PLUGIN_ROOT / "skills/research/brief-template.md").read_text())
        code, line = self.quiet(runlog.start, "t", "r", str(bad), "timer", now=NOW)
        self.assertEqual(code, 1)
        self.assertIn("refused", (self.base / "run-log.md").read_text())

    def test_a_good_brief_starts_a_dated_run(self):
        # Guards: a rerun overwriting an earlier run's log, report or index (run.md section 4).
        code, run = self.quiet(runlog.start, "t", "r", str(self.brief), "person", now=NOW)
        self.assertEqual((code, run), (0, "r-20261205-100000"))
        text = runlog.log_path("t", run).read_text()
        self.assertIn("started by: person", text)
        self.assertIn("sonnet medium", text)

    def test_a_second_start_in_the_same_second_keeps_the_first_log(self):
        # Guards: a timer retry overwriting the first run's log and token lines.
        _, run = self.quiet(runlog.start, "t", "r", str(self.brief), "timer", depth="light", now=NOW)
        self.legacy(run)
        self.quiet(runlog.add_tokens, "t", run, 1000, "q1a", now=NOW)
        code, _ = self.quiet(runlog.start, "t", "r", str(self.brief), "timer", depth="light", now=NOW)
        self.assertEqual(code, 1)
        self.assertIn("tokens +1000", runlog.log_path("t", run).read_text())

    def test_the_ceiling_stops_new_work(self):
        # Guards: a run that spends past its depth's ceiling (R13).
        _, run = self.quiet(runlog.start, "t", "r", str(self.brief), "person", depth="light", now=NOW)
        self.legacy(run)
        self.assertEqual(self.quiet(runlog.add_tokens, "t", run, 100000, "q1a", now=NOW)[0], 0)
        code, line = self.quiet(runlog.add_tokens, "t", run, 400000, "q1b", now=NOW)
        self.assertEqual(code, 2)
        self.assertIn("ceiling", line)

    def test_reading_leaves_room_for_checks_and_writing(self):
        # Guards: reading uses the whole budget, so nothing is left to check or write the report.
        _, run = self.quiet(runlog.start, "t", "r", str(self.brief), "person", depth="light", now=NOW)
        self.legacy(run)
        code, line = self.quiet(runlog.add_tokens, "t", run, 300000, "q1a", reading=True, now=NOW)
        self.assertEqual(code, 4)
        self.assertTrue(line.startswith("stop reading"))
        # Guards: a run that read its share and then wrote no report (first real run, 2026-12-05).
        self.assertEqual(self.quiet(runlog.add_tokens, "t", run, 10000, "claim check", now=NOW)[0], 0)

    def test_a_running_run_holds_its_full_ceiling_against_the_day(self):
        # Guards: two runs together passing the daily cap because the first had used little so far.
        self.quiet(runlog.start, "t", "r", str(self.brief), "person", depth="medium", now=NOW)
        code, line = self.quiet(runlog.start, "t", "s", str(self.brief), "timer", depth="medium",
                                now=NOW + datetime.timedelta(minutes=5))
        self.assertEqual(code, 1)
        self.assertIn("daily cap", (self.base / "run-log.md").read_text())

    def test_a_finished_run_counts_only_what_it_used(self):
        # Guards: a finished run blocking the rest of the day with tokens it never spent.
        _, run = self.quiet(runlog.start, "t", "r", str(self.brief), "person", depth="medium", now=NOW)
        self.legacy(run)
        self.quiet(runlog.add_tokens, "t", run, 200000, "all", now=NOW)
        self.searched(run)
        self.assertEqual(self.quiet(runlog.end, "t", run, "done", "all checks passed", check="12 of 12")[0], 0)
        self.assertEqual(runlog.today_sum(NOW.date()), 200000)
        self.assertEqual(self.quiet(runlog.start, "t", "s", str(self.brief), "timer", depth="medium",
                                    now=NOW + datetime.timedelta(minutes=5))[0], 0)

    def test_saved_copies_never_stand_in_for_searching(self):
        # Guards: a run whose cap was filled by earlier saved copies ending "done" without searching (run 3, 2026-12-05).
        _, run = self.quiet(runlog.start, "t", "r", str(self.brief), "timer", depth="light", now=NOW)
        runlog.note("t", run, "step 3: 0 new saved, 10 reused")
        code, line = self.quiet(runlog.end, "t", run, "done", "report written")
        self.assertEqual(code, 5)
        self.assertIn("searched", line)
        self.assertIn("end: stopped · search steps not in the log", runlog.log_path("t", run).read_text())

    def test_a_run_that_searched_ends_done(self):
        # Guards: the search check refusing a run that did every search step.
        _, run = self.quiet(runlog.start, "t", "r", str(self.brief), "timer", depth="light", now=NOW)
        self.searched(run)
        self.assertEqual(self.quiet(runlog.end, "t", run, "done", "report written")[0], 0)
        self.assertIn("end: done", runlog.log_path("t", run).read_text())

    def test_one_searched_question_is_not_enough(self):
        # Guards: a run that searched one question and skipped the others ending "done" (fresheyes w-0f231e6b).
        _, run = self.quiet(runlog.start, "t", "r", str(self.brief), "timer", depth="light", now=NOW)
        for line in ("searched: Q1 route 1 · 8 results", "map: none newer", "last look: Reddit · nothing new"):
            runlog.note("t", run, line)
        code, line = self.quiet(runlog.end, "t", run, "done", "report written")
        self.assertEqual(code, 5)
        self.assertIn("searched q2", line)

    def test_a_brief_without_a_map_needs_no_map_note(self):
        # Guards: a brief that says "none" for the map being refused for a step it never asked for.
        self.brief.write_text(self.brief.read_text().replace("## The map\n", "## The map\n\nnone\n\n## Old map\n"))
        _, run = self.quiet(runlog.start, "t", "r", str(self.brief), "timer", depth="light", now=NOW)
        self.searched(run, map_note=False)
        self.assertEqual(self.quiet(runlog.end, "t", run, "done", "report written")[0], 0)

    def records(self, run, coordinator, workers, when="2026-12-05T10:30:00"):
        # A session's records as Claude Code writes them: its own .jsonl, and each worker's under <id>/subagents/.
        folder = pathlib.Path(self.folder.name) / "projects"
        record = folder / "s1.jsonl"
        (folder / "s1" / "subagents").mkdir(parents=True, exist_ok=True)
        stamp = datetime.datetime.fromisoformat(when).astimezone(datetime.timezone.utc).isoformat()

        def lines(usages, who):
            out = []
            for number, usage in enumerate(usages):
                call = {"type": "assistant", "timestamp": stamp, "message": {"id": f"{who}-m{number}", "usage": usage}}
                out += [json.dumps(call)] * 2  # a call's usage repeats on each of its lines
            return "\n".join(out + ["not json"]) + "\n"

        record.write_text(lines(coordinator, "c"))
        for number, usages in enumerate(workers):
            (folder / "s1" / "subagents" / f"agent-a{number}.jsonl").write_text(lines(usages, f"w{number}"))
        search_proof.record({"tool_name": "Bash", "session_id": "s1", "transcript_path": str(record),
                             "tool_response": {"stdout": run}, "tool_input": {"command": "python3 runlog.py start t r"}},
                            now=NOW + datetime.timedelta(minutes=1))
        return record

    def test_tokens_are_counted_from_the_session_records(self):
        # Guards: the cap counting 0 because teammate workers report no total (run human-touch, 2026-12-05), and the
        # coordinator left out; cache reads count a tenth, each call once, calls before the run not at all.
        _, run = self.quiet(runlog.start, "t", "r", str(self.brief), "person", depth="light", now=NOW)
        usage = {"input_tokens": 1000, "cache_creation_input_tokens": 2000, "output_tokens": 500,
                 "cache_read_input_tokens": 10000}
        record = self.records(run, [usage], [[usage, usage], [usage]])
        before = json.dumps({"type": "assistant", "timestamp": "2026-12-05T00:00:00Z",
                             "message": {"id": "old", "usage": {"input_tokens": 999999}}})
        record.write_text(record.read_text() + before + "\n")
        code, line = self.quiet(runlog.add_tokens, "t", run, 0, "check", now=NOW)
        self.assertEqual((code, line), (0, "go"))
        self.assertEqual(runlog.used(runlog.log_path("t", run).read_text()), 4 * 4500)
        self.assertIn("(coordinator 4500, workers 13500 in 2 records)", runlog.log_path("t", run).read_text())

    def test_the_records_stop_a_run_past_its_ceiling(self):
        # Guards: a run passing its ceiling while its workers report nothing.
        _, run = self.quiet(runlog.start, "t", "r", str(self.brief), "person", depth="light", now=NOW)
        self.records(run, [{"output_tokens": 1}], [[{"output_tokens": 300000}], [{"output_tokens": 150000}]])
        code, line = self.quiet(runlog.add_tokens, "t", run, 0, "check", now=NOW)
        self.assertEqual(code, 2)
        self.assertIn("ceiling", line)

    def test_a_call_is_counted_at_its_largest_line(self):
        # Guards: a call whose output grows over its streamed lines counted at its first, smallest line.
        _, run = self.quiet(runlog.start, "t", "r", str(self.brief), "person", depth="light", now=NOW)
        record = self.records(run, [{"output_tokens": 1}], [])
        stamp = datetime.datetime.fromisoformat("2026-12-05T10:30:00").astimezone(datetime.timezone.utc).isoformat()
        grown = [json.dumps({"type": "assistant", "timestamp": stamp,
                             "message": {"id": "g", "usage": {"output_tokens": n}}}) for n in (5, 9000, 20)]
        record.write_text(record.read_text() + "\n".join(grown) + "\n")
        self.quiet(runlog.add_tokens, "t", run, 0, "check", now=NOW)
        self.assertEqual(runlog.used(runlog.log_path("t", run).read_text()), 9001)

    def test_deleting_the_count_line_does_not_switch_to_reported_totals(self):
        # Guards: an agent (or a planted page line) removing the count line to turn the ceiling and the cap off.
        _, run = self.quiet(runlog.start, "t", "r", str(self.brief), "person", depth="light", now=NOW)
        log = runlog.log_path("t", run)
        log.write_text(log.read_text().replace(runlog.COUNT_LINE + "\n", ""))
        code, line = self.quiet(runlog.add_tokens, "t", run, 0, "check", now=NOW)
        self.assertEqual(code, 2)
        self.assertIn("cannot be counted", line)

    def test_a_run_whose_records_are_missing_stops(self):
        # Guards: counting nothing and going on, when the records were never tied to the run or are gone.
        _, run = self.quiet(runlog.start, "t", "r", str(self.brief), "person", depth="light", now=NOW)
        self.assertEqual(self.quiet(runlog.add_tokens, "t", run, 50000, "check", now=NOW)[0], 2)
        self.records(run, [{"output_tokens": 10}], []).unlink()
        code, line = self.quiet(runlog.add_tokens, "t", run, 0, "check", now=NOW)
        self.assertEqual(code, 2)
        self.assertIn("cannot be counted", line)

    def test_the_end_line_has_the_last_count(self):
        # Guards: the writer's and the audit's tokens missing from "tokens used" and the day's sum.
        _, run = self.quiet(runlog.start, "t", "r", str(self.brief), "person", depth="light", now=NOW)
        self.records(run, [{"output_tokens": 7000}], [[{"output_tokens": 3000}]])
        self.quiet(runlog.end, "t", run, "stopped", "test")
        self.assertIn("tokens used: 10000", runlog.log_path("t", run).read_text())

    def test_ultra_light_never_starts_a_run_and_a_brief_names_its_depth(self):
        # Guards: a quick look-up made into a full run (brief, workers, checks: 2.6M tokens for a "light" run,
        # 2026-12-05), and a brief's depth misread when one depth's name is inside another's.
        code, _ = self.quiet(runlog.start, "t", "r", str(self.brief), "person", depth="ultra-light", now=NOW)
        self.assertEqual(code, 1)
        self.assertIn("needs no run", (self.base / "run-log.md").read_text())
        self.assertEqual(self.quiet(runlog.start, "t", "r", str(self.brief), "person", depth="_about", now=NOW)[0], 1)
        self.assertEqual(runlog.brief_depth(self.brief.read_text().replace("## Depth\n\nlight", "## Depth\n\ndeep")),
                         "deep")

    def test_a_resumed_worker_is_counted_once(self):
        # Guards: a resumed worker's running total added again, stopping runs early (run 4 logged 936k).
        _, run = self.quiet(runlog.start, "t", "r", str(self.brief), "person", depth="light", now=NOW)
        self.legacy(run)
        self.quiet(runlog.add_tokens, "t", run, 150000, "q2a", worker="abc", now=NOW)
        self.quiet(runlog.add_tokens, "t", run, 160000, "q2a-fix", worker="abc", now=NOW)
        self.quiet(runlog.add_tokens, "t", run, 20000, "q1a", worker="def", now=NOW)
        self.assertEqual(runlog.used(runlog.log_path("t", run).read_text()), 180000)

    def test_a_run_ends_once(self):
        # Guards: a "stopped" run rewritten as "done" by a second end (run 4, 2026-12-05).
        _, run = self.quiet(runlog.start, "t", "r", str(self.brief), "timer", depth="light", now=NOW)
        self.quiet(runlog.end, "t", run, "done", "report written")
        self.searched(run)
        code, line = self.quiet(runlog.end, "t", run, "done", "report written")
        self.assertEqual(code, 1)
        self.assertIn("already ended", line)
        text = runlog.log_path("t", run).read_text()
        self.assertEqual(text.count("end: "), 1)
        self.assertIn("end: stopped", text)

    def test_notes_without_real_searches_do_not_end_done(self):
        # Guards: an agent writing "searched:" notes for searches that never ran (side agent, run 4).
        _, run = self.quiet(runlog.start, "t", "r", str(self.brief), "timer", depth="light", now=NOW)
        questions = runlog.brief_gate.parts(self.brief.read_text()).get("Questions", "")
        import re
        for qid in sorted(set(re.findall(r"\bQ\d+\b", questions))):
            runlog.note("t", run, f"searched: {qid} route 1")
        runlog.note("t", run, "map: none newer")
        runlog.note("t", run, "last look: Reddit")
        code, line = self.quiet(runlog.end, "t", run, "done", "report written")
        self.assertEqual(code, 5)
        self.assertIn("search calls (0 seen", line)

    def test_the_agent_cannot_write_search_call_lines(self):
        # Guards: the proof line being written by the agent through runlog.py note.
        _, run = self.quiet(runlog.start, "t", "r", str(self.brief), "timer", depth="light", now=NOW)
        code, _ = self.quiet(runlog.note, "t", run, "search call 2026-12-05T10:01:00 WebSearch: x")
        self.assertEqual(code, 1)
        self.assertNotIn("search call", runlog.log_path("t", run).read_text())

    def test_batched_searches_before_their_notes_end_done(self):
        # Guards: a run that searched in a batch, then wrote its notes, being stopped (run 5, 2026-12-05).
        _, run = self.quiet(runlog.start, "t", "r", str(self.brief), "timer", depth="light", now=NOW)
        import re
        questions = runlog.brief_gate.parts(self.brief.read_text()).get("Questions", "")
        ids = sorted(set(re.findall(r"\bQ\d+\b", questions)))
        later = NOW + datetime.timedelta(minutes=1)
        self.quiet(search_proof.record, {"tool_name": "Bash", "session_id": "s1", "tool_response": {"stdout": run},
                                         "tool_input": {"command": "python3 runlog.py start t r --brief b"}}, now=NOW)
        for n in range(len(ids) + 1):
            search_proof.record({"tool_name": "WebSearch", "session_id": "s1", "tool_input": {"query": f"q{n}"}},
                                now=later)
        for qid in ids:
            runlog.note("t", run, f"searched: {qid} route 1")
        runlog.note("t", run, "last look: Reddit")
        runlog.note("t", run, "map: none newer")
        self.assertEqual(self.quiet(runlog.end, "t", run, "done", "report written")[0], 0)

    def test_one_search_cannot_stand_behind_two_notes(self):
        # Guards: one real search followed by notes for several searches passing the proof check.
        _, run = self.quiet(runlog.start, "t", "r", str(self.brief), "timer", depth="light", now=NOW)
        later = NOW + datetime.timedelta(minutes=1)
        self.quiet(search_proof.record, {"tool_name": "Bash", "session_id": "s1", "tool_response": {"stdout": run},
                                         "tool_input": {"command": "python3 runlog.py start t r --brief b"}}, now=NOW)
        search_proof.record({"tool_name": "WebSearch", "session_id": "s1", "tool_input": {"query": "x"}}, now=later)
        runlog.note("t", run, "searched: Q1 route 1")
        runlog.note("t", run, "searched: Q2 route 1")
        code, line = self.quiet(runlog.end, "t", run, "done", "report written")
        self.assertEqual(code, 5)
        self.assertIn("searched: Q2", line)


if __name__ == "__main__":
    unittest.main()
