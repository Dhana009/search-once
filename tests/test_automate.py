"""Tests for scripts/automate.py, automation_run.py, store.py and notice.py: the automation's life, end to end.

Claude Code is replaced by a stand-in that writes what a real run writes (candidates.json, a session record), calls
finish, writes messages.json by the plan finish printed and calls send, as the prompts say, so no test starts a real session or touches the network. Each test names its harm.
"""

import contextlib
import datetime
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
import unittest.mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import automate  # noqa: E402
import automation_run  # noqa: E402
import notice  # noqa: E402
import route  # noqa: E402
import settings  # noqa: E402
import store  # noqa: E402
import videos  # noqa: E402

EXAMPLE = (settings.PLUGIN_ROOT / "skills/automations/brief-example-ai-briefing.md").read_text(encoding="utf-8")
FULL = {"Fits what you care about (Look for)": 2, "You can use it, or it changes something you do": 2,
        "New to you": 2, "Covered by several independent sources": 1, "From the maker or a trusted source": 1,
        "Fresh (since the last run)": 2}


def items_messages(picks: list) -> list:
    """What a model writes for the default plan (items): a header, then one message per pick."""
    return [{"title": f"ai-briefing: {len(picks)} pick{'' if len(picks) == 1 else 's'}", "body": "Reply to one.", "picks": []}] + [
        {"title": f"{n}/{len(picks)} {p['line']}", "body": f"Why: {p['reason']}\n{{{n}}}", "picks": [n]}
        for n, p in enumerate(picks, 1)]


def say(function, *arguments):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = function(*arguments)
    return code, out.getvalue()


class AutomateTest(unittest.TestCase):
    """Add, trial, on, run, briefing, notice, off, remove: the person's whole journey in code."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        here = pathlib.Path(self.tmp.name)
        self.here = here
        os.environ["CLAUDE_PLUGIN_DATA"] = str(here / "data")
        os.environ["CLAUDE_CONFIG_DIR"] = str(here / "claude")
        own = here / "own.json"
        own.write_text(json.dumps({"research_root": str(here / "research"),
                                   "automations": {"folder": str(here / "autos")}}), encoding="utf-8")
        os.environ[settings.USER_ENV] = str(own)
        self.brief = here / "brief.md"
        self.brief.write_text(EXAMPLE, encoding="utf-8")
        self.items = [{"line": "Tool A reads PDFs for agents", "link": "https://a.dev", "category": "tool",
                       "date": datetime.datetime.now().astimezone().isoformat(), "scores": FULL, "reason": "you use PDFs"},
                      {"line": "Weak thing", "link": "https://w.dev", "category": "misc", "scores": {}, "reason": "-"}]
        self.commands = []
        self.messages = items_messages  # what the model writes by the plan; None: no messages.json (a failed call)
        self.compose_prompt = ""
        self.logged_in = True
        self.summary_answer = {"type": "result", "subtype": "success", "is_error": False,
                               "result": "The talk shows three ways to cut agent cost.",
                               "usage": {"input_tokens": 4000, "output_tokens": 200}}
        patcher = unittest.mock.patch.object(automation_run.subprocess, "run", side_effect=self.fake_claude)
        patcher.start()
        self.addCleanup(patcher.stop)
        real_step = route.try_step

        def fake_step(step, row, target, *rest):
            """A plain read that works for every web page, with no network; the other steps as they are."""
            if step == "web" and "blocked" in row["link"]:
                return "HTTP 403"
            if step == "web":
                target.write_text(f"# {row['source']}\n\nthe page's text\n", encoding="utf-8")
                return ""
            return real_step(step, row, target, *rest)
        stepper = unittest.mock.patch.object(route, "try_step", side_effect=fake_step)
        stepper.start()
        self.addCleanup(stepper.stop)

    def tearDown(self):
        for name in ("CLAUDE_PLUGIN_DATA", "CLAUDE_CONFIG_DIR", settings.USER_ENV):
            os.environ.pop(name, None)
        self.tmp.cleanup()

    def fake_claude(self, command, **_):
        """What a real run leaves: a session record with one model call, candidates.json, then finish."""
        if "--system-prompt" in command:  # a video summary's own claude -p (videos.py)
            return subprocess.CompletedProcess(command, 0, stdout=json.dumps(self.summary_answer).encode("utf-8"),
                                               stderr=b"")
        if command[1:3] == ["auth", "status"]:
            return subprocess.CompletedProcess(command, 0, stdout=json.dumps({"loggedIn": self.logged_in}))
        self.commands.append(command)
        session = command[command.index("--session-id") + 1]
        name, run = command[2].split("finish ")[-1].split()[:2]
        record = self.here / "claude" / "projects" / "p" / f"{session}.jsonl"
        record.parent.mkdir(parents=True, exist_ok=True)
        call = {"type": "assistant", "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "message": {"id": "m1", "usage": {"input_tokens": 1000, "output_tokens": 500}}}
        record.write_text(json.dumps(call) + "\n", encoding="utf-8")
        if self.items is not None:
            path = automation_run.run_folder(name, run) / automation_run.CANDIDATES
            path.write_text(json.dumps({"candidates": self.items, "skipped": []}), encoding="utf-8")
            if getattr(self, "calls_finish", True):
                with contextlib.redirect_stdout(io.StringIO()) as said:
                    automation_run.finish(name, run)
                self.compose_prompt = said.getvalue()
                folder = automation_run.run_folder(name, run)
                if self.messages is not None and (folder / automation_run.RANKED).exists():
                    picks = json.loads((folder / automation_run.RANKED).read_text(encoding="utf-8"))["picks"]
                    messages = self.messages(picks) if callable(self.messages) else self.messages
                    (folder / automation_run.MESSAGES).write_text(json.dumps(messages), encoding="utf-8")
                if getattr(self, "calls_send", True) and not automation_run._ended(name, run):
                    with contextlib.redirect_stdout(io.StringIO()):
                        automation_run.send(name, run)
        return subprocess.CompletedProcess(command, 0)

    def added(self):
        self.assertEqual(say(automate.add, str(self.brief))[0], 0)

    def test_add_keeps_the_research_root_and_starts_off(self):
        # Guards: a timer run writing briefings into whatever folder the scheduler starts in; an unapproved
        # automation running on its own.
        code, out = say(automate.add, str(self.brief))
        self.assertEqual(code, 0, out)
        state = store.state("ai-briefing")
        self.assertFalse(state["on"])
        self.assertEqual(state["research_root"], (self.here / "research").resolve().as_posix())
        self.assertEqual(say(automate.switch, "ai-briefing", True)[0], 1)  # no trial yet: refused

    def test_a_changed_brief_needs_a_new_trial_and_yes(self):
        # Guards: a brief with new sources, Size or times running and spending on the timer on the old approval.
        self.added()
        store.update("ai-briefing", on=True, trial={"run": "r"}, trial_run="r")
        self.assertEqual(say(automate.add, str(self.brief))[0], 0)  # the same brief: state stays
        self.assertTrue(store.state("ai-briefing")["on"])
        self.brief.write_text(EXAMPLE.replace("Count: 5", "Count: 7"), encoding="utf-8")
        self.assertEqual(say(automate.add, str(self.brief))[0], 0)
        state = store.state("ai-briefing")
        self.assertFalse(state["on"])
        self.assertNotIn("trial", state)
        self.assertEqual(say(automate.switch, "ai-briefing", True)[0], 1)

    def agreed(self, summary, text):
        self.brief.write_text(text, encoding="utf-8")
        return say(automate.add, str(self.brief), summary)

    def test_an_agreed_change_keeps_it_on_with_its_seen_list(self):
        # Guards: an agreed change switching the automation off, or losing its seen list so old items come back.
        self.added()
        store.update("ai-briefing", on=True, trial={"run": "r"}, trial_run="r")
        seen = store.folder("ai-briefing") / "seen.json"
        seen.write_text('{"https://a.dev": "2026-12-01"}', encoding="utf-8")
        code, out = self.agreed("Bring back 7 instead of 5; nothing costs more.", EXAMPLE.replace("Count: 5", "Count: 7"))
        self.assertEqual(code, 0, out)
        state = store.state("ai-briefing")
        self.assertTrue(state["on"])
        self.assertIn("trial", state)
        self.assertEqual(seen.read_text(encoding="utf-8"), '{"https://a.dev": "2026-12-01"}')
        self.assertIn("Count: 7", store.brief_path("ai-briefing").read_text(encoding="utf-8"))
        lines = (store.folder("ai-briefing") / automate.CHANGES).read_text(encoding="utf-8").splitlines()
        entry = json.loads(lines[-1])
        self.assertEqual((entry["changed"], entry["summary"], entry["sources_checked"]),
                         (["Bring back"], "Bring back 7 instead of 5; nothing costs more.", []))

    def test_an_agreed_change_that_costs_more_must_say_so(self):
        # Guards: a bigger Size or a paid source applied without the person having been told what it costs.
        self.added()
        bigger = EXAMPLE.replace("ultra-light", "600k")
        code, out = self.agreed("Look deeper each run.", bigger)
        self.assertEqual(code, 1)
        self.assertIn("costs more", out)
        self.assertNotIn("600k", store.brief_path("ai-briefing").read_text(encoding="utf-8"))  # nothing applied
        paid = EXAMPLE.replace("| X | https://x.com/home | neo |", "| LinkedIn | https://www.linkedin.com/feed/ | apify |")
        self.assertEqual(self.agreed("Add LinkedIn.", paid)[0], 1)
        self.assertEqual(self.agreed("Look deeper: each run costs up to $1.80 instead of $0.90.", bigger)[0], 0)
        self.assertIn("600k", store.brief_path("ai-briefing").read_text(encoding="utf-8"))

    def test_an_agreed_new_source_that_cannot_be_read_is_named(self):
        # Guards: a source that cannot be read dropped silently; every unchanged source read again for nothing.
        self.added()
        store.update("ai-briefing", on=True, trial={"run": "r"})
        more = EXAMPLE.replace("| X | https://x.com/home | neo |",
                               "| X | https://x.com/home | neo |\n| Blocked blog | https://blocked.dev/ | web |")
        code, out = self.agreed("Also watch the Blocked blog.", more)
        self.assertEqual(code, 0, out)
        self.assertIn("cannot be read: Blocked blog (web: HTTP 403", out.replace("plain read", "web"))
        entry = json.loads((store.folder("ai-briefing") / automate.CHANGES).read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual(entry["sources_checked"], ["Blocked blog"])
        self.assertEqual(len(entry["cannot_read"]), 1)
        self.assertTrue(store.state("ai-briefing")["on"])
        self.assertIn("Blocked blog", store.brief_path("ai-briefing").read_text(encoding="utf-8"))  # kept, named

    def test_show_gives_the_talk_this_automations_own_files(self):
        # Guards: a talk about one automation reading another's briefings (ai-briefing-2's beside ai-briefing's).
        self.added()
        store.update("ai-briefing", trial={"run": "x"})
        say(automation_run.start, "ai-briefing")
        quick = self.here / "research" / "ai-briefing" / "quick"
        (quick / "2099-01-01-0000-ai-briefing-2x.md").write_text("other", encoding="utf-8")
        code, out = say(automate.show, "ai-briefing")
        self.assertEqual(code, 0)
        shown = [line.split(": ", 1)[1] for line in out.splitlines() if line.startswith("briefing: ")]
        self.assertEqual(shown, [store.state("ai-briefing")["last_briefing"]])
        self.assertIn(f"brief: {store.brief_path('ai-briefing').as_posix()}", out)

    def test_an_incomplete_brief_is_refused(self):
        # Guards: a broken brief scheduled.
        self.brief.write_text(EXAMPLE.replace("Count: 5", "Count: lots"), encoding="utf-8")
        code, out = say(automate.add, str(self.brief))
        self.assertEqual(code, 1)
        self.assertIn("Count", out)
        self.assertEqual(store.names(), [])

    def test_trial_then_on_then_a_run_sends_one_notice(self):
        # Guards: the person's journey failing anywhere between setup and the first notice on their phone.
        self.added()
        code, out = say(automation_run.start, "ai-briefing", True, "person")
        self.assertEqual(code, 0, out)
        state = store.state("ai-briefing")
        trial = pathlib.Path(state["trial"]["briefing"])
        self.assertTrue(trial.is_file())
        self.assertEqual(notice.take(), [])  # a trial is shown in the chat, never sent
        # Guards: a trial marking its picks as sent, so the first real run would skip them.
        self.assertFalse((store.folder("ai-briefing") / "seen.json").exists())
        self.assertEqual(say(automate.switch, "ai-briefing", True)[0], 0)
        self.items[0] = dict(self.items[0], link="https://b.dev", line="Tool B")
        self.assertEqual(say(automation_run.start, "ai-briefing")[0], 0)
        sent = notice.take()
        # Guards: a briefing as one wall of text, so the person cannot reply to a single item from their phone.
        self.assertEqual(len(sent), 2)  # the header, then one message per pick
        self.assertEqual((sent[0]["topic"], sent[0]["level"], sent[0]["title"]),
                         ("search-once.briefing.result", "success", "ai-briefing: 1 pick"))
        self.assertEqual(sent[1]["title"], "1/1 Tool B")
        # Guards: a phone reply to an item that cannot be tied to its automation and item.
        self.assertEqual((sent[1]["automation"], sent[1]["link"]), ("ai-briefing", "https://b.dev"))
        self.assertIn("https://b.dev", sent[1]["body"])
        self.assertEqual(notice.take(), [])  # sent once
        self.assertTrue((store.folder("ai-briefing") / "seen.json").exists())  # a real run marks its picks as sent
        briefing = pathlib.Path(store.state("ai-briefing")["last_briefing"])  # the file stays on the computer
        text = briefing.read_text(encoding="utf-8")
        self.assertEqual(briefing.parent.resolve(), (self.here / "research" / "ai-briefing" / "quick").resolve())
        self.assertIn("- Weak thing (https://w.dev)", text)  # Also seen keeps all found
        self.assertIn("Tokens: 1500 of 300000", text)
        self.assertIn("X (no way could read it: neo: not connected to Claude Code", text)
        readme = (self.here / "research" / "ai-briefing" / "README.md").read_text(encoding="utf-8")
        self.assertIn(f"(quick/{briefing.name})", readme)

    def test_an_older_hub_module_still_sends_each_notice_once(self):
        # Guards: a chat still running the older hub module (it never says --done) sending the same briefing every
        # five minutes after the notice file learned to wait for --done.
        self.added()
        store.update("ai-briefing", trial={"run": "x"})
        say(automation_run.start, "ai-briefing")
        code, out = say(automate.main, ["notices"])
        self.assertEqual(len(json.loads(out)), 2)
        self.assertEqual(say(automate.main, ["notices"])[1].strip(), "[]")

    def test_nothing_is_sent_twice(self):
        # Guards: the same item sent on two days (goal 3).
        self.added()
        store.update("ai-briefing", trial={"run": "x"})
        say(automation_run.start, "ai-briefing")
        self.assertEqual(len(notice.take()), 2)  # the header and the one pick
        say(automation_run.start, "ai-briefing", False, "timer", datetime.datetime.now() + datetime.timedelta(seconds=2))
        self.assertEqual(notice.take(), [])  # same link again: sent before, no picks, no notice
        self.assertIn("done: 0 picks", store.state("ai-briefing")["last_result"])

    def test_the_run_gets_only_narrow_tools(self):
        # Guards: an unwatched run that reads strangers' pages getting a shell, the browser, or any site.
        self.added()
        say(automation_run.start, "ai-briefing", True, "person")
        command = self.commands[0]
        tools = command[command.index("--allowedTools") + 1].split(",")
        self.assertIn("--strict-mcp-config", command)  # no MCP servers: no logged-in browser
        self.assertIn("WebFetch(domain:news.ycombinator.com)", tools)
        self.assertNotIn("WebFetch(domain:x.com)", tools)  # neo rows are never fetched
        self.assertFalse([t for t in tools if t.startswith("Bash") and "automate.py" not in t])
        self.assertFalse([t for t in tools if t in ("Bash", "WebFetch", "Write", "Edit", "Agent")])
        # Claude Code matches file rules only as Edit(path) (a Write(path) rule is ignored: 2026-12-06 trial).
        self.assertFalse([t for t in tools if t.startswith("Write")])
        writes = [t for t in tools if t.startswith("Edit")]
        self.assertEqual(len(writes), 1)
        self.assertIn("/runs/", writes[0])
        self.assertEqual(command[command.index("--max-budget-usd") + 1], "0.9")

    def test_a_run_that_forgets_finish_is_finished_in_code(self):
        # Guards: a briefing lost because the model ended before its last command.
        self.added()
        self.calls_finish = False
        self.assertEqual(say(automation_run.start, "ai-briefing", True, "person")[0], 0)
        self.assertIn("done", store.state("ai-briefing")["last_result"])

    # The message plan (design "The message plan"): the run packs the picks by the person's words; code guards it.

    def strong(self, link: str, line: str) -> dict:
        return dict(self.items[0], link=link, line=line)

    def test_a_brief_with_no_plan_gets_the_default_plan(self):
        # Guards: a brief written before the Message plan part getting no messages, or messages by no known plan.
        self.added()
        store.update("ai-briefing", trial={"run": "x"})
        self.assertEqual(say(automation_run.start, "ai-briefing")[0], 0)
        auto = settings.load()["automations"]
        self.assertIn(auto["message_plans"][auto["message_plan"]], self.compose_prompt)
        self.assertNotIn("https://a.dev", self.compose_prompt)  # the model gets numbers, never the links
        self.assertIn('"number": 1', self.compose_prompt)
        self.assertNotIn("message plan not used", pathlib.Path(store.state("ai-briefing")["last_briefing"]).read_text(
            encoding="utf-8"))

    def test_the_persons_own_plan_makes_the_messages(self):
        # Guards: the person's own way of packing the messages ignored, or sent with no links in it.
        plan = "One message with all Anthropic and OpenAI items, best first. Every other item its own message."
        self.brief.write_text(EXAMPLE + f"\n## Message plan\n\n{plan}\n", encoding="utf-8")
        self.added()
        store.update("ai-briefing", trial={"run": "x"})
        self.items = [self.strong("https://anthropic.com/a", "Claude adds X"),
                      dict(self.strong("https://openai.com/b", "Codex adds Y"), category="model"),
                      dict(self.strong("https://c.dev", "Tool C"), category="paper")]
        self.messages = [{"title": "Anthropic and OpenAI", "body": "Claude adds X {1}\nCodex adds Y {2}", "picks": [1, 2]},
                         {"title": "Tool C", "body": "{3}", "picks": [3]}]
        self.assertEqual(say(automation_run.start, "ai-briefing")[0], 0)
        self.assertIn(plan, self.compose_prompt)
        sent = notice.take()
        self.assertEqual([s["title"] for s in sent], ["Anthropic and OpenAI", "Tool C"])
        self.assertIn("Claude adds X https://anthropic.com/a\nCodex adds Y https://openai.com/b", sent[0]["body"])
        self.assertEqual((sent[0]["link"], sent[1]["link"]), ("", "https://c.dev"))

    def test_an_old_message_style_still_names_its_plan(self):
        # Guards: a brief with the old "Message style" part refused, or its style dropped for the default.
        self.brief.write_text(EXAMPLE + "\n## Message style\n\ndigest\n", encoding="utf-8")
        self.added()
        store.update("ai-briefing", trial={"run": "x"})
        self.assertEqual(say(automation_run.start, "ai-briefing")[0], 0)
        self.assertIn(settings.load()["automations"]["message_plans"]["digest"], self.compose_prompt)

    def test_a_failed_model_call_sends_the_fixed_messages_and_says_why(self):
        # Guards: no message at all when the run's model call failed after ranking, or a silent switch of layout.
        self.added()
        store.update("ai-briefing", trial={"run": "x"})
        self.messages, self.calls_send = None, False
        self.assertEqual(say(automation_run.start, "ai-briefing")[0], 0)
        sent = notice.take()
        self.assertEqual([s["link"] for s in sent], ["", "https://a.dev"])  # the header, then the pick
        self.assertEqual(sent[0]["body"], settings.load()["automations"]["message_reply_hint"])
        text = pathlib.Path(store.state("ai-briefing")["last_briefing"]).read_text(encoding="utf-8")
        self.assertIn("message plan not used: the run wrote no messages", text)

    def test_messages_that_break_a_guard_are_never_sent(self):
        # Guards: a link the model copied from a page reaching the phone because the plan said so.
        self.added()
        store.update("ai-briefing", trial={"run": "x"})
        self.messages = [{"title": "Today", "body": "Read https://evil.example now {1}", "picks": [1]}]
        self.assertEqual(say(automation_run.start, "ai-briefing")[0], 0)
        sent = notice.take()
        self.assertNotIn("evil.example", json.dumps(sent))
        self.assertEqual(len(sent), 2)
        text = pathlib.Path(store.state("ai-briefing")["last_briefing"]).read_text(encoding="utf-8")
        self.assertIn("message plan not used: message 1 writes a web address of its own", text)

    # Video summaries (videos.py) and the Copy to folder, through a whole run.

    def video_run(self, trial: bool = False):
        """A run whose best pick is a video with captions (no network): gives its briefing's text."""
        self.items[0] = dict(self.items[0], link="https://www.youtube.com/watch?v=talk", line="A talk on agent cost")

        def captions(link, target, ledger=None, speech_too=True):
            target.write_text(f"# A talk\n\nLink: {link}\n\nthe words of the talk\n", encoding="utf-8")
            return True

        with unittest.mock.patch.object(videos.save, "fetch_video", side_effect=captions):
            code, out = say(automation_run.start, "ai-briefing", trial, "person" if trial else "timer")
        self.assertEqual(code, 0, out)
        return pathlib.Path(store.state("ai-briefing")["last_briefing"]).read_text(encoding="utf-8")

    def test_a_video_summary_reaches_the_plan_and_the_briefing(self):
        # Guards: a summary made and paid for that the phone messages and the briefing never show.
        self.added()
        text = self.video_run(trial=True)
        self.assertIn('"summary": "The talk shows three ways to cut agent cost."', self.compose_prompt)
        self.assertIn("  Summary: The talk shows three ways to cut agent cost.", text)
        # Guards: the summary's own session spending outside the run's count (1500 the run, 4200 the summary).
        self.assertIn("Tokens: 5700 of 300000", text)

    def test_a_failed_summary_call_never_fails_the_run(self):
        # Guards: one failed model call for a video costing the person the whole briefing.
        self.added()
        self.summary_answer = {"type": "result", "subtype": "error_during_execution", "is_error": True,
                               "usage": {"input_tokens": 10, "output_tokens": 0}}
        text = self.video_run(trial=True)
        self.assertIn("A talk on agent cost", text)
        self.assertIn("no summary of pick 1 (the summary call failed (error_during_execution))", text)
        self.assertIn("done", store.state("ai-briefing")["last_result"])

    def copy_brief(self, folder: str):
        self.brief.write_text(EXAMPLE.replace("## Copy to\n\nnone", f"## Copy to\n\n{folder}"), encoding="utf-8")
        self.added()

    def test_each_real_run_is_copied_to_the_persons_folder(self):
        # Guards: "how do you remember what you have done": a run's briefing, sources and summaries only inside the
        # plugin's own folders, or a trial's copy mixed in with the real runs.
        copies = self.here / "Notizen ü" / "briefings"
        self.copy_brief(str(copies))
        self.video_run(trial=True)
        self.assertFalse(copies.exists())  # a trial leaves no copy
        store.update("ai-briefing", trial={"run": "x"})
        self.items[0] = dict(self.items[0], line="Another talk")
        self.video_run()
        runs = list((copies / "ai-briefing").iterdir())
        self.assertEqual(len(runs), 1)
        names = sorted(p.relative_to(runs[0]).as_posix() for p in runs[0].rglob("*") if p.is_file())
        briefing = pathlib.Path(store.state("ai-briefing")["last_briefing"])
        self.assertIn(briefing.name, names)
        self.assertIn("sources.md", names)
        self.assertTrue([n for n in names if n.startswith("sources/video-1-") and n.endswith(".summary.md")])
        self.assertTrue([n for n in names if n.startswith("sources/video-1-") and not n.endswith(".summary.md")])
        self.assertEqual((runs[0] / briefing.name).read_text(encoding="utf-8"), briefing.read_text(encoding="utf-8"))

    def test_a_copy_that_fails_only_adds_a_skipped_line(self):
        # Guards: a full disk or a missing drive in the copy folder failing the run or stopping its notices.
        blocked = self.here / "a-file"
        blocked.write_text("not a folder", encoding="utf-8")
        self.copy_brief(str(blocked))
        store.update("ai-briefing", trial={"run": "x"})
        text = self.video_run()
        self.assertIn(f"not copied to {blocked}", text)
        self.assertIn("done", store.state("ai-briefing")["last_result"])
        self.assertTrue(notice.take())  # the messages still go

    def test_a_copy_folder_the_check_cannot_use_is_named(self):
        # Guards: copies written into the plugin's folder (lost at the next update) or to a folder relative to
        # wherever the scheduler starts.
        for folder, words in (("briefings/mine", "is not a full path"),
                              (str(settings.PLUGIN_ROOT / "copies"), "inside the plugin's folder")):
            self.brief.write_text(EXAMPLE.replace("## Copy to\n\nnone", f"## Copy to\n\n{folder}"), encoding="utf-8")
            code, out = say(automate.add, str(self.brief))
            self.assertEqual(code, 1)
            self.assertIn(words, out)

    def test_a_run_with_nothing_found_fails_with_a_notice(self):
        # Guards: a silent failure (the old digest failed for two days and nobody knew).
        self.added()
        self.items = None
        code, _ = say(automation_run.start, "ai-briefing")
        self.assertEqual(code, 1)
        sent = notice.take()
        self.assertEqual((sent[0]["level"], sent[0]["topic"]), ("error", "search-once.briefing.failed"))
        self.assertTrue(store.state("ai-briefing")["last_result"].startswith("failed:"))

    def test_the_daily_cap_stops_a_run_before_it_starts(self):
        # Guards: automations spending past the person's daily cap (goal 3).
        self.added()
        own = json.loads(pathlib.Path(os.environ[settings.USER_ENV]).read_text(encoding="utf-8"))
        own["daily_cap_tokens"] = 100000
        pathlib.Path(os.environ[settings.USER_ENV]).write_text(json.dumps(own), encoding="utf-8")
        code, out = say(automation_run.start, "ai-briefing")
        self.assertEqual(code, 1)
        self.assertIn("daily token cap", out)
        self.assertEqual(self.commands, [])

    def test_automation_runs_count_in_the_daily_sum(self):
        # Guards: research and automations each spending a full day's cap.
        import runlog
        self.added()
        say(automation_run.start, "ai-briefing", True, "person")
        self.assertEqual(runlog.today_sum(datetime.date.today()), 1500)

    def test_off_list_and_remove(self):
        # Guards: a paused automation still shown as on; remove deleting briefings the person did not agree to.
        self.added()
        say(automation_run.start, "ai-briefing", True, "person")
        say(automate.switch, "ai-briefing", True)
        self.assertIn("ai-briefing · on · next", say(automate.list_all, datetime.datetime.now())[1])
        say(automate.switch, "ai-briefing", False)
        self.assertIn("off (paused)", say(automate.list_all, datetime.datetime.now())[1])
        code, out = say(automate.remove, "ai-briefing", False)
        self.assertIn("1 briefings stay", out)
        self.assertEqual(store.names(), [])
        self.assertEqual(len(list((self.here / "research" / "ai-briefing" / "quick").glob("*.md"))), 1)


    # The login folder: a run a scheduler starts uses the person's login, and a run with no login says so.

    def test_the_login_folder_recorded_at_add_reaches_the_run(self):
        # Guards: every scheduled run "Not logged in" because launchd, Task Scheduler or systemd give no
        # CLAUDE_CONFIG_DIR (the old AI digest died of this).
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.here / "claude")
        self.added()
        os.environ.pop("CLAUDE_CONFIG_DIR")  # what a scheduler gives
        seen = []
        real = self.fake_claude

        def claude(command, **options):
            seen.append((options.get("env") or {}).get("CLAUDE_CONFIG_DIR"))
            os.environ["CLAUDE_CONFIG_DIR"] = seen[-1] or ""  # the stand-in writes its record where claude would
            try:
                return real(command, **options)
            finally:
                os.environ.pop("CLAUDE_CONFIG_DIR", None)
        automation_run.subprocess.run.side_effect = claude
        code, out = say(automation_run.start, "ai-briefing", True, "person")
        self.assertEqual(code, 0, out)
        self.assertEqual(seen, [str(self.here / "claude")] * 2)  # the login check and the run itself
        self.assertIn("Tokens: 1500 of", pathlib.Path(store.state("ai-briefing")["last_briefing"]).read_text(
            encoding="utf-8"))  # the record was found in that folder too

    def test_not_logged_in_ends_stopped_with_what_to_do(self):
        # Guards: a run with no login failing silently, or a notice showing the person's whole folder path.
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.here / "profiles" / "p1" / "home")
        self.added()

        def logged_out(command, stdout=None, **_):
            if command[1:3] == ["auth", "status"]:  # the check could not tell: the run's own output must
                return subprocess.CompletedProcess(command, 1, stdout="")
            stdout.write("Not logged in · Please run /login\n")
            return subprocess.CompletedProcess(command, 1)
        automation_run.subprocess.run.side_effect = logged_out
        code, out = say(automation_run.start, "ai-briefing")
        self.assertEqual(code, 1)
        state = store.state("ai-briefing")
        self.assertIn("login: run /login in the config folder p1/home", state["last_result"])
        sent = notice.take()
        self.assertEqual(sent[0]["topic"], notice.FAILED)
        self.assertIn("p1/home", sent[0]["body"])
        self.assertNotIn(str(self.here), sent[0]["body"])
        log = automation_run.run_folder("ai-briefing", state["last_run_id"]) / "run-log.md"
        self.assertIn("stopped · login:", log.read_text(encoding="utf-8"))
        os.environ.pop("CLAUDE_CONFIG_DIR")

    def test_a_logged_out_run_stops_before_any_source_is_read(self):
        # Guards: a login broken for days spending Apify money on every run before claude -p fails (side review).
        self.added()
        self.logged_in = False
        with unittest.mock.patch.object(automation_run.route, "read_all") as read:
            code, out = say(automation_run.start, "ai-briefing")
        self.assertEqual(code, 1)
        read.assert_not_called()
        self.assertEqual(self.commands, [])  # no headless run either
        self.assertIn("login: run /login", store.state("ai-briefing")["last_result"])
        self.assertEqual(notice.take()[0]["topic"], notice.FAILED)

    def test_a_research_run_with_no_login_says_so(self):
        # Guards: run.py (a timer's research run) reporting a logged-out run as some other failure.
        import run as research_run  # noqa: PLC0415
        brief = self.here / "research-brief.md"
        brief.write_text("x", encoding="utf-8")

        def logged_out(command, stdout=None, **_):
            stdout.write("Not logged in\n")
            return subprocess.CompletedProcess(command, 1)
        with unittest.mock.patch.object(research_run.brief_gate, "problems", return_value=[]), \
                unittest.mock.patch.object(research_run, "lacks_tools", return_value=False), \
                unittest.mock.patch.object(research_run.subprocess, "run", side_effect=logged_out), \
                unittest.mock.patch.object(research_run.runlog, "refuse") as refused:
            code = say(research_run.start, "t", "r", str(brief))[0]
        self.assertEqual(code, 3)
        self.assertIn("login: run /login", refused.call_args[0][2])


if __name__ == "__main__":
    unittest.main()
