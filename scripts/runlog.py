"""The run log and the cost count of a research run (run.md, sections 4 and 5).

Commands (from any folder; <topic> is a folder under the research_root setting):
  "<python>" "<plugin>/scripts/runlog.py" start <topic> <report> --brief <brief.md> --by <person|timer|program> [--depth D]
      Refuses (exit 1, logged in <research_root>/run-log.md) an unapproved brief or a run the daily cap cannot hold;
      else makes notes/<report>-<YYYYMMDD-HHMMSS>/ with its run log and prints that report name.
  "<python>" "<plugin>/scripts/runlog.py" tokens <topic> <run report> <n> --step <step> [--reading] [--worker <agent id>]
      Counts the run's tokens. A run tied to its session (the plugin's hook writes a "transcript:" line after
      `runlog.py start`) is counted from Claude Code's own records of the session: the coordinator and every worker
      since the run started, n ignored; a run whose records cannot be read gets "stop" (exit 2), never a guess.
      Otherwise (only a log marked as from before 0.4.2) it adds n tokens. With --worker, n is the worker's reported total so far (a resumed worker reports its running
      total), and only the increase since its last report is added. Prints "go"; "stop reading: <why>" (exit 4) once the reading share is passed: no new reading,
      but the claim check, the report and the audit go on; or "stop: <why>" (exit 2) once the run's ceiling or the
      day's cap is passed: no new work may start.
  "<python>" "<plugin>/scripts/runlog.py" note <topic> <run report> <line>
      Adds a line (a skipped step and why, sources saved, reused, blocked).
  "<python>" "<plugin>/scripts/runlog.py" end <topic> <run report> <done|stopped> <why> [--check C] [--audit A]
      Writes the end line; a log with no end line is a run still going. A run ends once: a second end is refused
      (exit 1) and the first end line stands. "done" needs the search steps in the log:
      a "searched: …" note, and "map: …" and "last look: …" notes when the brief has those parts (not "none");
      without them the run ends "stopped" and the command exits 5, so saved copies can never stand in for searching.
      The notes alone are not proof: "done" also needs "search call" lines, written by the plugin's hook
      (search_proof.py) for this session's real searches: at least one new line before each "searched:" and
      "last look:" note (write each note right after its search). WebSearch, WebFetch of a search API, or Bash curl.
  "<python>" "<plugin>/scripts/runlog.py" today
      Prints today's token sum across all runs (finished: used; still going: full ceiling).
"""

import argparse
import datetime
import json
import pathlib
import re
import sys

import brief as brief_gate
import settings

END = "end: "
TOKENS = re.compile(r"^- tokens \+(\d+) ")
CEILING = re.compile(r"^ceiling: (\d+)$", re.M)
STARTED = re.compile(r"^started: (\S+)", re.M)
BRIEF = re.compile(r"^brief: (.+)$", re.M)
WORKER_TOTAL = r"^- tokens \+\d+ .*\(worker {} total (\d+)\)$"
COUNTED = re.compile(r"^- tokens counted (\d+) ", re.M)
TRANSCRIPT = re.compile(r"^transcript: (.+)$", re.M)
# A video summary's own session (videos.py): its tokens, which the session's records do not hold.
SUMMARY = re.compile(r"^- tokens summary (\d+) ", re.M)
# Written by start: this run is counted from the session's records, so a missing record stops it (0.4.2).
COUNT_LINE = "count: from the session's records"
# Only a log from before 0.4.2 carries this instead: without it (and with a transcript line) a run is counted from
# the records, so deleting COUNT_LINE can never switch the ceiling and the daily cap to the agent's own numbers.
LEGACY_LINE = "count: from reported totals (a log from before 0.4.2)"
# The search steps a finished run must show (SKILL step 3): the note's start, and the brief part that asks for it.
SEARCH_STEPS = (("searched:", ""), ("map:", "The map"), ("last look:", "Last look"))


def base() -> pathlib.Path:
    """The folder that holds every research topic."""
    return pathlib.Path(settings.load()["research_root"]).expanduser()


def log_path(topic: str, report: str) -> pathlib.Path:
    """A run's log file."""
    return base() / topic / "notes" / report / "run-log.md"


def used(text: str) -> int:
    """Tokens a run log has counted: its last count from the session's records, or the sum it was given."""
    added = sum(int(m.group(1)) for m in (TOKENS.match(line) for line in text.splitlines()) if m)
    counted = [int(found) for found in COUNTED.findall(text)]
    return max([added] + counted[-1:])


def extra(text: str) -> int:
    """Tokens of the run's own extra sessions (the video summaries), written to its log as they end."""
    return sum(int(found) for found in SUMMARY.findall(text))


def record_calls(path: pathlib.Path, since: datetime.datetime, seen: dict, need: bool = False) -> int:
    """Adds the model calls one session record (a .jsonl file Claude Code writes) made since a time to seen.

    Each call is counted once. Its lines may differ (output tokens can grow over a call's streamed lines), so the
    largest value of each field over its lines is kept, never the first. Raises ValueError (bad bytes, a call with no usable time) or OSError when the record cannot be
    understood, and, with need, when it holds no call since the time: that is never counted as 0.
    """
    found = 0
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines()):
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        message = entry.get("message") if isinstance(entry, dict) else None
        usage = message.get("usage") if isinstance(message, dict) else None
        if entry.get("type") != "assistant" or not isinstance(usage, dict):
            continue
        when = datetime.datetime.fromisoformat(str(entry.get("timestamp", "")).replace("Z", "+00:00"))
        if when.tzinfo is None:
            raise ValueError("a model call with no time zone")
        if when < since:
            continue
        found += 1
        key = message.get("id") or (str(path), number)
        merged = seen.setdefault(key, {})
        for field, value in usage.items():
            if isinstance(value, (int, float)) and not isinstance(value, bool) and value > merged.get(field, 0):
                merged[field] = value
    if need and not found:
        raise ValueError("no model call since the run started")
    return found


def weighed(calls: dict, weight: float) -> int:
    """Tokens of model calls: input, cache writes and output in full and cache reads at weight.

    Cache reads cost a tenth of fresh input (Anthropic's prices), and counted in full they would be most of the
    number (run human-touch, 2026-12-05: 14M of 15M).
    """
    total = 0.0
    for usage in calls.values():
        total += sum(int(usage.get(key) or 0) for key in ("input_tokens", "cache_creation_input_tokens",
                                                            "output_tokens"))
        total += weight * int(usage.get("cache_read_input_tokens") or 0)
    return int(total)


def counted_from_records(text: str) -> bool:
    """True for a run counted from the session's records: every run except a log marked LEGACY_LINE with no
    transcript line (so deleting the count line, or the transcript line, does not switch the ceiling off)."""
    return bool(TRANSCRIPT.search(text)) or LEGACY_LINE not in text


def session_count(text: str) -> tuple:
    """(coordinator, workers, worker records) since the run started, or None when the records cannot be read.

    The coordinator is the session's own record; its workers are the records Claude Code keeps beside it, in
    <record without .jsonl>/subagents/. Every worker active since the start counts, as the run cannot tell its own from
    another task's in the same session; counting more is the safe side of a cap.
    """
    found = TRANSCRIPT.findall(text)
    start = STARTED.search(text)
    if not found or not start:
        return None
    record = pathlib.Path(found[-1].strip())
    try:
        since = datetime.datetime.fromisoformat(start.group(1)).astimezone()
        weight = settings.load()["token_count"]["cache_read_weight"]
        mine, others = {}, {}
        record_calls(record, since, mine, need=True)  # the coordinator has always made a call since the start
        paths = sorted((record.parent / record.stem / "subagents").glob("*.jsonl"))
        for path in paths:
            theirs = {}
            record_calls(path, since, theirs)
            # A call written to both the session record and a worker's record is counted once, as the coordinator's.
            others.update({key: usage for key, usage in theirs.items() if key not in mine})
    except (OSError, ValueError):
        return None
    return weighed(mine, weight), weighed(others, weight), len(paths)


def today_sum(day: datetime.date, root: pathlib.Path = None) -> int:
    """Today's tokens across every run: a finished run its tokens used, a run still going its full ceiling.

    Every automation's runs count too (design automations.md: the daily cap covers research and automations).
    root is the research folder (default: the research_root setting), for an automation that keeps its own.
    """
    total = 0
    logs = list((root or base()).glob("*/notes/*/run-log.md"))
    logs += list(settings.automations_folder().glob("*/runs/*/run-log.md"))
    for log in logs:
        text = log.read_text(encoding="utf-8")
        start = STARTED.search(text)
        if not start or not start.group(1).startswith(day.isoformat()):
            continue
        ceiling = CEILING.search(text)
        finished = any(line.startswith(END) for line in text.splitlines())
        total += used(text) if finished or not ceiling else max(int(ceiling.group(1)), used(text))
    return total


def refuse(by: str, brief_path: str, why: str) -> int:
    """Logs a refused run in <research_root>/run-log.md (run.md section 4)."""
    path = base() / "run-log.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().isoformat(timespec="seconds")
    with path.open("a", encoding="utf-8") as out:
        out.write(f"- refused {stamp} · started by {by} · brief {brief_path} · {why}\n")
    print(f"refused: {why}")
    return 1


def start(topic: str, report: str, brief_path: str, by: str, depth: str = "", now: datetime.datetime = None) -> int:
    """Checks the brief and the daily cap, then makes the run's folder and log."""
    values = settings.load()
    now = now or datetime.datetime.now()
    path = pathlib.Path(brief_path)
    if not path.is_file():
        return refuse(by, brief_path, "no brief at that path")
    text = path.read_text(encoding="utf-8")
    template = (settings.PLUGIN_ROOT / values["brief"]["template"]).read_text(encoding="utf-8")
    missing = brief_gate.problems(text, template)
    if missing:
        return refuse(by, brief_path, "brief not approved or not complete: " + "; ".join(missing[:3]))
    depth = depth or brief_depth(text) or values["default_depth"]
    if depth.startswith("_") or depth not in values["depths"]:
        return refuse(by, brief_path, f"unknown depth {depth}")
    if values["depths"][depth].get("run", True) is False:
        return refuse(by, brief_path, f"{depth} needs no run: answer directly (research skill, 'Depth')")
    ceiling = values["depths"][depth]["token_ceiling"]
    day = today_sum(now.date())
    if day + ceiling > values["daily_cap_tokens"]:
        return refuse(by, brief_path, f"daily cap reached ({day} used or held, {ceiling} more asked, cap "
                                      f"{values['daily_cap_tokens']})")
    run = f"{report}-{now.strftime('%Y%m%d-%H%M%S')}"
    log = log_path(topic, run)
    if log.exists():
        return refuse(by, brief_path, f"a run named {run} already exists; its log is never overwritten")
    log.parent.mkdir(parents=True, exist_ok=True)
    roles = values["models"]
    estimate = values["depths"][depth]["sources"] * values["tokens_per_source"]
    log.write_text("\n".join([
        f"# Run log: {run}", "",
        f"started: {now.isoformat(timespec='seconds')}", f"started by: {by}", f"brief: {path.resolve()}",
        f"depth: {depth}", f"ceiling: {ceiling}",
        "workers: " + ", ".join(f"{name} {role['model']} {role['effort']}" for name, role in roles.items()),
        f"estimate: {estimate} tokens (log only)", COUNT_LINE, "", "## Steps", ""]), encoding="utf-8")
    print(run)
    return 0


def brief_depth(text: str) -> str:
    """The depth named in the brief's Depth part, or ""."""
    part = brief_gate.parts(text).get(settings.load()["brief"]["depth_part"], "")
    names = sorted((name for name in settings.load()["depths"] if not name.startswith("_")), key=len, reverse=True)
    found = re.search(r"(?<![\w-])(" + "|".join(map(re.escape, names)) + r")(?![\w-])", part.lower())
    return found.group(1) if found else ""


def add_tokens(topic: str, run: str, count: int, step: str, reading: bool = False,
               now: datetime.datetime = None, worker: str = "") -> int:
    """Counts tokens; says stop once the ceiling, the reading share or the daily cap is passed.

    A worker resumed with SendMessage reports its running total, not what the resume cost (run 4, 2026-12-05: a
    helper's 151k, 161k and 162k were added as 474k). With worker, count is that total and only the rise is added.
    """
    values = settings.load()
    now = now or datetime.datetime.now()
    log = log_path(topic, run)
    text = log.read_text(encoding="utf-8")
    line = f"- tokens +{count} {step}"
    if counted_from_records(text):
        # Counted from the session's records, never from what a worker reports: teammate workers report nothing
        # (run human-touch, 2026-12-05, counted 0 of about 2M).
        counted = session_count(text)
        if counted is None:
            with log.open("a", encoding="utf-8") as out:
                out.write(f"- tokens not counted {step}: no readable session record\n")
            print("stop: tokens cannot be counted (no readable session record for this run; /search-once:setup)")
            return 2
        coordinator, workers, files = counted
        line = (f"- tokens counted {coordinator + workers} {step} (coordinator {coordinator}, workers {workers} "
                f"in {files} records)")
    elif worker:
        seen = re.findall(WORKER_TOTAL.format(re.escape(worker)), log.read_text(encoding="utf-8"), re.M)
        last = int(seen[-1]) if seen else 0
        line = f"- tokens +{max(0, count - last)} {step} (worker {worker} total {max(count, last)})"
    with log.open("a", encoding="utf-8") as out:
        out.write(line + "\n")
    text = log.read_text(encoding="utf-8")
    ceiling = int(CEILING.search(text).group(1))
    spent = used(text)
    why = ""
    if spent >= ceiling:
        why = f"run ceiling passed ({spent} of {ceiling})"
    elif today_sum(now.date()) - max(ceiling, spent) + spent > values["daily_cap_tokens"]:
        why = "daily cap passed"
    if why:
        print(f"stop: {why}")
        return 2
    if reading and spent >= values["reading_share"] * ceiling:
        # Only reading ends: the rest of the ceiling is kept for the claim check, the report and the audit.
        print(f"stop reading: reading share passed ({spent} of {int(values['reading_share'] * ceiling)})")
        return 4
    print("go")
    return 0


def note(topic: str, run: str, line: str) -> int:
    """Adds one line to the run log; never a "search call" line, which only the hook writes."""
    if line.strip().lower().startswith(SEARCH_CALL[2:].strip()):
        print("refused: search call lines are written only by the search hook")
        return 1
    with log_path(topic, run).open("a", encoding="utf-8") as out:
        out.write(f"- {line}\n")
    return 0


SEARCH_CALL = "- search call "


def missing_searches(text: str) -> list:
    """The search steps a run log does not show; saved copies filling the cap must never skip them (2026-12-05)."""
    found = BRIEF.search(text)
    brief_path = pathlib.Path(found.group(1).strip()) if found else None
    asked = brief_gate.parts(brief_path.read_text(encoding="utf-8")) if brief_path and brief_path.is_file() else {}
    noted = [line[2:].lower() for line in text.splitlines() if line.startswith("- ")]
    missing = []
    for start_, part in SEARCH_STEPS:
        if part and asked.get(part, "").strip().lower().rstrip(".") in ("", "none"):
            continue
        if not any(line.startswith(start_) for line in noted):
            missing.append(start_.rstrip(":"))
        elif not part:
            # Every question needs its own searched note, not one note for the whole run.
            ids = sorted({i.lower() for name, body in asked.items() if "question" in name.lower()
                          for i in re.findall(r"\bQ\d+\b", body)})
            missing += [f"searched {i}" for i in ids
                        if not any(n.startswith(start_) and re.search(rf"\b{i}\b", n) for n in noted)]
    # Proof the agent does not write: the hook's lines for real search calls (run 4, 2026-12-05).
    # By each "searched:" or "last look:" note, the hook must have seen at least as many search calls as there are
    # such notes so far: one search cannot stand behind two notes, and searches may run in a batch before their notes
    # (run 5, 2026-12-05: three searches, then three notes, was wrongly stopped by a one-call-per-gap rule).
    calls, notes, bare = 0, 0, []
    for line in text.splitlines():
        if line.startswith(SEARCH_CALL):
            calls += 1
        elif line.lower().startswith(("- searched:", "- last look:")):
            notes += 1
            if calls < notes:
                bare.append(line[2:30])
    if bare:
        missing.append(f"search calls (0 seen by the hook before: {'; '.join(bare)})")
    return missing


def end(topic: str, run: str, state: str, why: str, check: str = "", audit: str = "") -> int:
    """Writes the run's end line, which marks it finished; "done" without the search steps ends "stopped"."""
    text = log_path(topic, run).read_text(encoding="utf-8")
    ended = [line for line in text.splitlines() if line.startswith(END)]
    if ended:
        # A run ends once: a later note must not turn a "stopped" run into "done" (run 4, 2026-12-05).
        print(f"refused: this run already ended: {ended[0]}")
        return 1
    counted = session_count(text) if counted_from_records(text) else None
    unread = ""
    if counted is not None:
        # The last count, so the writer and the audit are in "tokens used".
        with log_path(topic, run).open("a", encoding="utf-8") as out:
            out.write(f"- tokens counted {sum(counted[:2])} end (coordinator {counted[0]}, workers {counted[1]} in "
                      f"{counted[2]} records)\n")
        text = log_path(topic, run).read_text(encoding="utf-8")
    elif counted_from_records(text):
        # Never 0: a run whose records cannot be read is held at its full ceiling in the day's sum.
        unread = " · tokens not counted (no readable session record), held at the ceiling"
        with log_path(topic, run).open("a", encoding="utf-8") as out:
            out.write(f"- tokens counted {CEILING.search(text).group(1)} end (no readable session record; held at "
                      f"the ceiling)\n")
        text = log_path(topic, run).read_text(encoding="utf-8")
    code = 0
    missing = missing_searches(text) if state == "done" else []
    if state == "done" and counted is not None and counted[2] == 0:
        # The plan's helpers read and check; none found means their records were not found, not that there were none.
        missing.append("worker records (none found beside the session record)")
    if missing:
        state, why, code = "stopped", f"search steps not in the log: {', '.join(missing)} · {why}", 5
        print(f"stopped: search steps not in the log: {', '.join(missing)}")
    lines = [f"tokens used: {used(text)}"]
    if check:
        lines.append(f"check: {check}")
    if audit:
        lines.append(f"audit: {audit}")
    lines.append(f"{END}{state} · {why}{unread}")
    with log_path(topic, run).open("a", encoding="utf-8") as out:
        out.write("\n" + "\n".join(lines) + "\n")
    return code


def main(arguments: list) -> int:
    """Runs a command; gives the exit code."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    one = sub.add_parser("start")
    one.add_argument("topic"), one.add_argument("report")
    one.add_argument("--brief", required=True), one.add_argument("--by", choices=("person", "timer", "program"),
                                                                 required=True)
    one.add_argument("--depth", default="")
    two = sub.add_parser("tokens")
    two.add_argument("topic"), two.add_argument("run"), two.add_argument("count", type=int)
    two.add_argument("--step", required=True), two.add_argument("--reading", action="store_true")
    two.add_argument("--worker", default="")
    three = sub.add_parser("note")
    three.add_argument("topic"), three.add_argument("run"), three.add_argument("line")
    four = sub.add_parser("end")
    four.add_argument("topic"), four.add_argument("run"), four.add_argument("state", choices=("done", "stopped"))
    four.add_argument("why"), four.add_argument("--check", default=""), four.add_argument("--audit", default="")
    sub.add_parser("today")
    given = parser.parse_args(arguments)
    if given.command == "start":
        return start(given.topic, given.report, given.brief, given.by, given.depth)
    if given.command == "tokens":
        return add_tokens(given.topic, given.run, given.count, given.step, given.reading, worker=given.worker)
    if given.command == "note":
        return note(given.topic, given.run, given.line)
    if given.command == "end":
        return end(given.topic, given.run, given.state, given.why, given.check, given.audit)
    print(today_sum(datetime.date.today()))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
