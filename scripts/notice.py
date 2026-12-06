"""The notices a briefing leaves for the hub (design automations.md, section 8): one per briefing, sent once.

What is in this file:
- queue: adds one notice to <automations folder>/notices.json (code writes it; hooks/hub.tsx sends it).
- take: gives every notice not yet sent and marks them sent, so each goes out once.

A notice is {id, level, title, body, topic, url}: level "success" with topic search-once.briefing.result for a
briefing with picks, level "error" with topic search-once.briefing.failed (and why, and what to do) for a run that
failed. plugboard's relay carries a topic ending in .result or .failed to the person's phone; search-once holds no
Telegram code and no bot token. A briefing with no picks sends nothing ("nothing worth it means nothing sent").
"""

import datetime
import json
import pathlib

import settings

FILE = "notices.json"
RESULT = "search-once.briefing.result"
FAILED = "search-once.briefing.failed"


def _path() -> pathlib.Path:
    return settings.automations_folder() / FILE


def _read() -> list:
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return data if isinstance(data, list) else []


def _write(notices: list) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".json.part")
    part.write_text(json.dumps(notices, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    part.replace(path)


def queue(level: str, title: str, body: str, topic: str, url: str = "") -> dict:
    """Adds one notice; gives it. Sent notices older than the last 50 are dropped."""
    notices = _read()
    one = {"id": f"{datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')}", "level": level, "title": title,
           "body": body, "topic": topic, "sent": False}
    if url:
        one["url"] = url
    old_sent = [n["id"] for n in notices if n.get("sent")][-50:]  # keep the order the notices were made in
    kept = [n for n in notices if not n.get("sent") or n["id"] in old_sent]
    _write(kept + [one])
    return one


def give_back(notice_id: str) -> bool:
    """Marks one notice as not sent, for a session whose hub had no channel to carry it; True when found."""
    notices = _read()
    found = False
    for one in notices:
        if one.get("id") == notice_id and one.get("sent"):
            one["sent"], found = False, True
    if found:
        _write(notices)
    return found


def take() -> list:
    """Every notice not sent yet, oldest first, marked sent before it is given (sent once, never twice)."""
    notices = _read()
    waiting = [n for n in notices if not n.get("sent")]
    if waiting:
        for one in notices:
            one["sent"] = True
        _write(notices)
    return [{k: v for k, v in n.items() if k != "sent"} for n in waiting]
