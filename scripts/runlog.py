"""The run log and the cost count of a research run (run.md, sections 4 and 5).

Commands (from any folder; <topic> is a folder under the research_root setting):
  "<python>" "<plugin>/scripts/runlog.py" start <topic> <report> --brief <brief.md> --by <person|timer|program> [--depth D]
      Refuses (exit 1, logged in <research_root>/run-log.md) an unapproved brief or a run the daily cap cannot hold;
      else makes notes/<report>-<YYYYMMDD-HHMMSS>/ with its run log and prints that report name.
  "<python>" "<plugin>/scripts/runlog.py" tokens <topic> <run report> <n> --step <step> [--reading] [--worker <agent id>]
      Adds n tokens. With --worker, n is the worker's reported total so far (a resumed worker reports its running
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
# The search steps a finished run must show (SKILL step 3): the note's start, and the brief part that asks for it.
SEARCH_STEPS = (("searched:", ""), ("map:", "The map"), ("last look:", "Last look"))


def base() -> pathlib.Path:
    """The folder that holds every research topic."""
    return pathlib.Path(settings.load()["research_root"]).expanduser()


def log_path(topic: str, report: str) -> pathlib.Path:
    """A run's log file."""
    return base() / topic / "notes" / report / "run-log.md"


def used(text: str) -> int:
    """Tokens a run log has counted."""
    return sum(int(m.group(1)) for m in (TOKENS.match(line) for line in text.splitlines()) if m)


def today_sum(day: datetime.date) -> int:
    """Today's tokens across every run: a finished run its tokens used, a run still going its full ceiling."""
    total = 0
    for log in base().glob("*/notes/*/run-log.md"):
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
    if depth not in values["depths"]:
        return refuse(by, brief_path, f"unknown depth {depth}")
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
        f"estimate: {estimate} tokens (log only)", "", "## Steps", ""]), encoding="utf-8")
    print(run)
    return 0


def brief_depth(text: str) -> str:
    """The depth named in the brief's Depth part, or ""."""
    part = brief_gate.parts(text).get(settings.load()["brief"]["depth_part"], "")
    found = re.search(r"\b(light|medium|deep)\b", part.lower())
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
    line = f"- tokens +{count} {step}"
    if worker:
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
    code = 0
    missing = missing_searches(text) if state == "done" else []
    if missing:
        state, why, code = "stopped", f"search steps not in the log: {', '.join(missing)} · {why}", 5
        print(f"stopped: search steps not in the log: {', '.join(missing)}")
    lines = [f"tokens used: {used(text)}"]
    if check:
        lines.append(f"check: {check}")
    if audit:
        lines.append(f"audit: {audit}")
    lines.append(f"{END}{state} · {why}")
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
