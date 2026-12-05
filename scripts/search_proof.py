"""Proof of searching that the agent does not write: a PostToolUse hook (hooks/hooks.json).

Runs after every WebSearch, WebFetch and Bash call (call as JSON on stdin). A search is a tool in the settings, a
WebFetch of, or a curl/wget Bash command holding, a search-API pattern. It adds "- search call <time> <tool>: <query>"
to the open run logs (no end line, started within open_run_minutes) of the calling session, bound by the `runlog.py
start` call (a "session:" line). runlog.py end counts these lines; runlog.py note refuses them. Never blocks a call.
(2026-12-05: run 4 showed the agent's own "searched:" notes are not proof.)"""

import datetime
import json
import re
import sys

import runlog
import settings

def search_of(call: dict, values: dict) -> str:
    """The search a tool call made, or "" when it made none."""
    tool = call.get("tool_name", "")
    given = call.get("tool_input") or {}
    if tool in values["tools"]:
        return f"{tool}: {given.get('query', '')}"
    text = given.get("url", "") if tool == "WebFetch" else given.get("command", "") if tool == "Bash" else ""
    # A Bash command counts only as a real fetch: one that merely names an API (a runlog.py note, an echo) does not.
    fetch = tool == "WebFetch" or (re.search(r"\b(curl|wget)\b", text) and "runlog.py" not in text)
    return f"{tool}: {text}" if fetch and any(pattern in text for pattern in values["bash_patterns"]) else ""


def bind(call: dict) -> None:
    """A `runlog.py start` call ties its run log to the calling session, so only that session's searches count."""
    response = call.get("tool_response")
    out = (response.get("stdout", "") if isinstance(response, dict) else str(response or "")).split()
    command = (call.get("tool_input") or {}).get("command", "")
    if re.search(r"runlog\.py[\"']?\s+start\b", command) and out and call.get("session_id"):
        for log in runlog.base().glob(f"*/notes/{out[-1]}/run-log.md"):
            # The session's record (Claude Code's transcript_path): runlog.py counts the run's tokens from it.
            record = f"transcript: {call['transcript_path']}\n" if call.get("transcript_path") else ""
            with log.open("a", encoding="utf-8") as stream:
                stream.write(f"\nsession: {call['session_id']}\n{record}")


def open_runs(now: datetime.datetime, minutes: int, session: str = "") -> list:
    """Run logs of this session with no end line that started within the last minutes."""
    found = []
    for log in runlog.base().glob("*/notes/*/run-log.md"):
        text = log.read_text(encoding="utf-8")
        start = runlog.STARTED.search(text)
        if (not start or any(line.startswith(runlog.END) for line in text.splitlines())
                or not session or f"\nsession: {session}\n" not in text):
            continue
        try:
            if now - datetime.timedelta(minutes=minutes) <= datetime.datetime.fromisoformat(start.group(1)) <= now:
                found.append(log)
        except ValueError:
            continue
    return found


def record(call: dict, now: datetime.datetime = None) -> int:
    """Adds the search line to every open run log; gives how many logs got it."""
    values = settings.load()["search_proof"]
    now = now or datetime.datetime.now()
    bind(call)
    search = " ".join(search_of(call, values).split())[:300]
    if not search:
        return 0
    logs = open_runs(now, values["open_run_minutes"], call.get("session_id", ""))
    for log in logs:
        with log.open("a", encoding="utf-8") as out:
            out.write(f"- search call {now.isoformat(timespec='seconds')} {search}\n")
    return len(logs)


def main() -> int:
    """Reads the hook's JSON from stdin; never fails the call it follows."""
    try:
        record(json.load(sys.stdin))
    except Exception:  # noqa: BLE001 - a broken proof line must never block the agent's tool call.
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
