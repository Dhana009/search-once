"""The front door for automations (design automations.md, "APIs"): one command, one line per result.

Commands ("<python>" "<plugin>/scripts/automate.py" ...):
  add <brief.md> [--agreed "<summary>"]   checks the brief and keeps it in <automations folder>/<name>/ (off until
                        a trial is approved). A changed brief without --agreed switches it off: a new trial and yes
                        are needed. With --agreed (a change the person agreed in a talk, search-once:automation-feedback)
                        it applies at once: on stays on, the trial and seen list stay, the change is recorded in
                        changes.jsonl, and only new or changed Access sources are checked now, each that cannot be read
                        named. A change that costs more is refused unless the summary says so. The same brief again
                        changes nothing.
  list                  each automation: on or off, next run, last run and its result
  show <name>           (search-once:automation-feedback) where its brief is, its last briefings, its agreed changes
  replies <name>        (search-once:automation-feedback) the person's phone replies to its items, read from
                        plugboard relay's mailbox when it is there (replies.py); else "no phone replies yet"
  check <name>          reaches each source in Access once by its route (route.py; Apify: key and budget only, no paid
                        run); names each source no route can read, and why
  run <name> [--trial]  runs it once now; a trial's briefing is shown to the person before "on"
  on <name> | off <name> switches it on (only after a trial) or off
  remove <name> [--briefings]  deletes the automation's folder; its briefings stay in the research folder unless
                        --briefings is given (ask the person first)
  tick                  runs every automation that is on and due, one at a time; never fails (logs, exits 0)
  schedule install | remove | status   the one entry in this system's scheduler that runs tick
  finish <name> <run>   (inside a run, after scoring) ranks in code, then prints the person's message plan and the
                        numbered picks for the run to write messages.json (with no picks it closes the run at once)
  send <name> <run>     (the run's last step) checks messages.json against the guards (else the fixed items messages,
                        and the briefing says why), writes the briefing and queues the notices (none in a trial)
  tokens <name> <run>   (inside a run) "go", or "stop: why"
  notices               (hooks/hub.tsx) prints the notices not sent yet as JSON and claims them; --done <id> marks
                        one sent, --return <id> frees it, --hub-id <id> <hub id> keeps the id the hub gave it (a
                        phone reply carries it back)

Exit 0 on success. A name is the brief's "# Automation:" line: lower-case letters, digits and dashes.
"""

import argparse
import datetime
import json
import os
import pathlib
import re
import shutil
import sys
import time
import traceback

import automation_brief
import automation_run
import due
import login_folder
import notice
import replies
import route
import runlog
import settings
import store

LOCK = "tick.lock"
TICK_LOG = "tick.log"


def _exists(name: str) -> bool:
    if not automation_brief.NAME_SHAPE.match(name or "") or not store.brief_path(name).is_file():
        print(f"no automation named {name} (automate.py list)")
        return False
    return True


CHANGES = "changes.jsonl"


def _record_change(name: str, entry: dict) -> None:
    """Appends one agreed change to the automation's changes.jsonl (when, what changed, the summary)."""
    with (store.folder(name) / CHANGES).open("a", encoding="utf-8", newline="\n") as out:
        out.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _check_rows(name: str, brief: dict, rows: list) -> list:
    """Reaches the given Access rows once (as check does); prints a line each; gives the ones not reached."""
    unread = []
    for one in route.check_all(name, dict(brief, access=rows)):
        source = one["row"]["source"] or one["row"]["link"]
        if one["route"]:
            print(f"readable: {source} ({one['route']})")
        else:
            unread.append(f"{source}: {one['why']}")
            print(f"cannot be read: {source} ({one['why']}; runs skip it and the briefing says so; tell the person)")
    return unread


def add(path: str, agreed: str = None) -> int:
    source = pathlib.Path(path).expanduser()
    if not source.is_file():
        print(f"no brief at {path}")
        return 1
    text = source.read_text(encoding="utf-8")
    missing = automation_brief.problems(text)
    if missing:
        print("refused: the brief is not complete:")
        for problem in missing:
            print(f"- {problem}")
        return 1
    name = automation_brief.parse(text)["name"]
    known = store.brief_path(name).is_file()
    before = store.brief_path(name).read_text(encoding="utf-8") if known else ""
    changed = known and before != text
    if agreed is not None and changed:
        return _add_agreed(name, before, text, agreed.strip())
    store.folder(name).mkdir(parents=True, exist_ok=True)
    store.brief_path(name).write_text(text, encoding="utf-8", newline="\n")
    state = store.state(name)
    if changed:
        # A changed brief is a new contract (sources, Size, times): the old trial and yes do not carry over.
        state.pop("trial", None), state.pop("trial_run", None)
        state["on"] = False
        store.save_state(name, state)
    if not known or "research_root" not in state:
        # A timer starts runs from no particular folder: keep the research folder as it is now, absolute.
        store.update(name, on=state.get("on", False), research_root=runlog.base().resolve().as_posix(),
                     added=datetime.datetime.now().isoformat(timespec="seconds"))
    login_folder.record()  # a scheduler gives no CLAUDE_CONFIG_DIR: runs it starts use this one
    print(f"{'updated' if known else 'added'} {name}: {'on' if state.get('on') else 'off'}"
          f"{' (the brief changed: a new trial and your yes are needed)' if changed else ''}; next: automate.py check "
          f"{name}, then run {name} --trial")
    return 0


def _add_agreed(name: str, before: str, text: str, summary: str) -> int:
    """A change the person agreed in a talk: the agreement is the approval, so on, the trial and seen.json stay."""
    if not summary:
        print("refused: --agreed needs the summary the person said yes to")
        return 1
    old, new = automation_brief.parse(before), automation_brief.parse(text)
    costs = automation_brief.cost_changes(old, new)
    words = settings.load()["automations"]["cost_words"]
    if costs and not any(word in summary.lower() for word in words):
        print(f"refused: this change costs more ({'; '.join(costs)}), and the summary the person agreed does not say "
              f"so. Tell them the cost, get their yes again, then add it with that summary")
        return 1
    rows = automation_brief.changed_rows(old, new)
    unread = _check_rows(name, new, rows) if rows else []
    store.brief_path(name).write_text(text, encoding="utf-8", newline="\n")
    _record_change(name, {"at": datetime.datetime.now().isoformat(timespec="seconds"),
                          "changed": automation_brief.changed_parts(before, text), "summary": summary,
                          "cost": costs, "sources_checked": [r["source"] or r["link"] for r in rows],
                          "cannot_read": unread})
    state = store.state(name)
    print(f"updated {name}: {'on' if state.get('on') else 'off'} (the change you agreed applies from the next run; "
          f"recorded in {CHANGES}){f'; {len(unread)} source(s) cannot be read, named above' if unread else ''}")
    return 0


def _when(text: str) -> datetime.datetime:
    try:
        return datetime.datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None


def line(name: str, now: datetime.datetime) -> str:
    """One line for an automation, for list."""
    state = store.state(name)
    brief = automation_brief.parse(store.brief_path(name).read_text(encoding="utf-8"), now.date())
    nxt = due.next_time(brief["times"], now)
    switch = "on" if state.get("on") else "off (paused)"
    last = _when(state.get("last_run"))
    told = f"last {last.strftime('%Y-%m-%d %H:%M')} {state.get('last_result', '')}" if last else "never run"
    upcoming = f"next {nxt.strftime('%a %H:%M')}" if nxt and state.get("on") else "no next run"
    return f"{name} · {switch} · {upcoming} · {told}"


def list_all(now: datetime.datetime) -> int:
    found = store.names()
    if not found:
        print("none yet. Ask Claude to set one up.")
    for name in found:
        print(line(name, now))
    return 0


def show(name: str, last: int = 3) -> int:
    """What a talk about one automation reads: the brief's path, its last briefings (newest first), its changes."""
    state = store.state(name)
    brief = automation_brief.parse(store.brief_path(name).read_text(encoding="utf-8"))
    root = pathlib.Path(state.get("research_root") or runlog.base()) / (brief["topic"] or name) / "quick"
    mine = _own(name)
    found = sorted((p for p in root.glob("*.md") if mine.fullmatch(p.name)), key=lambda p: p.name, reverse=True)
    print(line(name, datetime.datetime.now()))
    print(f"brief: {store.brief_path(name).as_posix()}")
    for path in found[:last]:
        print(f"briefing: {path.as_posix()}")
    if not found:
        print("briefing: none yet")
    changes = store.folder(name) / CHANGES
    count = len(changes.read_text(encoding="utf-8").splitlines()) if changes.is_file() else 0
    print(f"changes agreed: {count}{f' ({changes.as_posix()})' if count else ''}")
    return 0


def check(name: str) -> int:
    """Reaches each source once by its route; exit 1 when one could not be read or Claude Code is missing."""
    brief = automation_brief.parse(store.brief_path(name).read_text(encoding="utf-8"))
    failed = 0
    for one in route.check_all(name, brief):
        source = one["row"]["source"]
        if one["route"] == "search":
            print(f"search: {source} (a topic; the run searches it: {one['row']['query']})")
        elif one["route"] == "apify":
            print(f"ready: {source} by Apify (key found, budget left; the trial runs it, at most "
                  f"${settings.load()['apify']['run_cap_usd']:g})")
        elif one["route"] == "neo":
            print(f"ready: {source} by BrowserOS neo (running; the run reads it before it starts)")
        elif one["route"]:
            print(f"reached: {source} by {one['route']}")
        else:
            failed += 1
            print(f"not reached: {source} ({one['why']}; runs skip it and the briefing says so)")
    if shutil.which(settings.load()["timer"]["claude_command"]) is None:
        failed += 1
        print("missing: Claude Code (claude) is not on this computer's PATH; runs cannot start")
    return 1 if failed else 0


def switch(name: str, on: bool) -> int:
    state = store.state(name)
    if on and not state.get("trial"):
        print(f"refused: {name} has no approved trial yet: run {name} --trial, show the briefing, then on")
        return 1
    if on:
        # From now: a time that passed before it was switched on is not run.
        store.update(name, on=True, switched_on=datetime.datetime.now().isoformat(timespec="seconds"))
    else:
        store.update(name, on=False)
    print(f"{name}: {'on' if on else 'off (paused by you)'}")
    return 0


def _own(name: str) -> "re.Pattern":
    """A briefing file of this automation: <YYYY-MM-DD-HHMM>-<name>.md, or -2, -3 after it (briefing.write)."""
    return re.compile(rf"\d{{4}}-\d{{2}}-\d{{2}}-\d{{4}}-{re.escape(name)}(-\d+)?\.md")


def remove(name: str, briefings: bool) -> int:
    state, brief = store.state(name), automation_brief.parse(store.brief_path(name).read_text(encoding="utf-8"))
    others = [_own(other) for other in store.names() if other != name]
    shutil.rmtree(store.folder(name))
    root = pathlib.Path(state.get("research_root") or runlog.base()) / (brief["topic"] or name) / "quick"
    mine = _own(name)
    # Only files of this automation: a file another automation's name also fits (ai-2 and ai) is left alone.
    kept = sorted(p for p in root.glob("*.md") if mine.fullmatch(p.name) and not any(o.fullmatch(p.name) for o in others))
    if briefings:
        for path in kept:
            path.unlink()
        print(f"removed {name} and its {len(kept)} briefings")
    else:
        print(f"removed {name}; its {len(kept)} briefings stay in {root.as_posix()}")
    return 0


def _log(text: str) -> None:
    path = settings.automations_folder() / TICK_LOG
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as out:
        out.write(f"{datetime.datetime.now().isoformat(timespec='seconds')} {text}\n")


def _lock() -> bool:
    """Takes the tick lock; a lock not refreshed for two run time limits (tick refreshes it before each
    automation, so one automation at most) is a crashed tick's and is taken over."""
    path = settings.automations_folder() / LOCK
    path.parent.mkdir(parents=True, exist_ok=True)
    stale = 2 * settings.load()["automations"]["timeout_minutes"] * 60
    try:
        if time.time() - path.stat().st_mtime > stale:
            path.unlink()
    except OSError:
        pass
    try:
        handle = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return False
    with os.fdopen(handle, "w", encoding="utf-8") as out:
        out.write(str(os.getpid()))
    return True


def tick(now: datetime.datetime = None) -> int:
    """Runs each automation that is on and due, one at a time, under one lock. Never fails the scheduler."""
    try:
        if not _lock():
            _log("skipped: another tick is running")
            return 0
        try:
            for name in store.names():
                moment = now or datetime.datetime.now()
                started = False
                try:
                    # Still alive: each automation can run up to the time limit, so the lock's age restarts here.
                    os.utime(settings.automations_folder() / LOCK)
                    state = store.state(name)
                    if not state.get("on"):
                        continue
                    text = store.brief_path(name).read_text(encoding="utf-8")
                    missing = automation_brief.problems(text)
                    if missing:
                        _log(f"error {name}: brief not complete: {'; '.join(missing[:2])}")
                        continue
                    brief = automation_brief.parse(text, moment.date())
                    since = max(filter(None, [_when(state.get("last_run")), _when(state.get("switched_on"))]),
                                default=moment)
                    slot = due.due(brief["times"], since, moment)
                    if slot is None:
                        continue
                    _log(f"run {name} for {slot.strftime('%Y-%m-%d %H:%M')}")
                    started = True
                    code = automation_run.start(name, by="timer")
                    _log(f"ran {name}: exit {code}")
                except Exception as error:  # noqa: BLE001 - one broken automation must not stop the others
                    _log(f"error {name}: " + traceback.format_exc().strip().splitlines()[-1])
                    if started:  # a run began: move last_run forward, or this slot stays due and every tick pays again
                        try:
                            automation_run._fail(name, f"the run broke ({error.__class__.__name__}: {error})",
                                                 "Its run log says more; try automate.py run " + name)
                        except Exception:  # noqa: BLE001 - even the record failed: log it, go on to the next
                            _log(f"error {name}: could not record the failure")
        finally:
            (settings.automations_folder() / LOCK).unlink(missing_ok=True)
    except Exception:  # noqa: BLE001 - tick never fails the scheduler
        try:
            _log("error: " + traceback.format_exc().strip().splitlines()[-1])
        except OSError:
            pass
    return 0


def main(arguments: list) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    adding = sub.add_parser("add")
    adding.add_argument("brief"), adding.add_argument("--agreed", metavar="SUMMARY")
    sub.add_parser("list")
    for name in ("check", "on", "off", "show", "replies"):
        sub.add_parser(name).add_argument("name")
    one = sub.add_parser("run")
    one.add_argument("name"), one.add_argument("--trial", action="store_true")
    two = sub.add_parser("remove")
    two.add_argument("name"), two.add_argument("--briefings", action="store_true")
    sub.add_parser("tick")
    three = sub.add_parser("schedule")
    three.add_argument("action", choices=("install", "remove", "status"))
    for name in ("finish", "send", "tokens"):
        part = sub.add_parser(name)
        part.add_argument("name"), part.add_argument("run")
    notices_part = sub.add_parser("notices")
    notices_part.add_argument("--return", dest="give_back", metavar="ID", help="free a notice (no channel carried it)")
    notices_part.add_argument("--claim", action="store_true", help="take notices to be marked sent one by one (--done)")
    notices_part.add_argument("--done", dest="done", metavar="ID", help="mark a notice sent (a channel carried it)")
    notices_part.add_argument("--hub-id", nargs=2, metavar=("ID", "HUB_ID"), help="keep the id the hub gave a notice")
    given = parser.parse_args(arguments)
    if given.command == "tick":
        return tick()
    if given.command == "add":
        return add(given.brief, given.agreed)
    if given.command == "list":
        return list_all(datetime.datetime.now())
    if given.command == "notices" and given.hub_id:
        return 0 if notice.record_hub_id(*given.hub_id) else 1
    if given.command == "notices" and given.done:
        return 0 if notice.mark_sent(given.done) else 1
    if given.command == "notices" and given.give_back:
        return 0 if notice.give_back(given.give_back) else 1
    if given.command == "notices":
        taken = notice.take()
        if not given.claim:  # a session with the older hub module (0.6.13 and before) never says --done: sent as it takes
            for one in taken:
                notice.mark_sent(one["id"])
        print(json.dumps(taken, ensure_ascii=False))
        return 0
    if given.command == "schedule":
        import scheduler  # here: only schedule needs it
        return scheduler.main(given.action)
    if not _exists(given.name):
        return 1
    if given.command == "check":
        return check(given.name)
    if given.command == "show":
        return show(given.name)
    if given.command == "replies":
        return replies.show(given.name)
    if given.command in ("on", "off"):
        return switch(given.name, given.command == "on")
    if given.command == "run":
        return automation_run.start(given.name, trial=given.trial, by="person")
    if given.command == "remove":
        return remove(given.name, given.briefings)
    if given.command == "finish":
        return automation_run.finish(given.name, given.run)
    if given.command == "send":
        return automation_run.send(given.name, given.run)
    return automation_run.tokens(given.name, given.run)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
