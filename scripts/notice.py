"""The notices a briefing leaves for the hub (design automations.md, section 8): one per briefing, sent once.

What is in this file:
- queue: adds one notice to <automations folder>/notices.json (code writes it; hooks/hub.tsx sends it).
- take: gives every notice not sent and not claimed by another session, and claims them for 5 minutes; mark_sent marks
  one sent after a channel carried it, give_back frees one. A run that ends mid-way loses nothing: the rest wait.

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
CLAIM_SECONDS = 300  # a session that took a notice has this long to send it before another may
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
    """Frees one notice for the next session to send (no channel carried it); True when found."""
    notices = _read()
    found = False
    for one in notices:
        if one.get("id") == notice_id and not one.get("sent"):
            one.pop("claimed", None)
            found = True
    if found:
        _write(notices)
    return found


def mark_sent(notice_id: str) -> bool:
    """Marks one notice as sent, after a channel carried it; True when found."""
    notices = _read()
    found = False
    for one in notices:
        if one.get("id") == notice_id:
            one["sent"], found = True, True
            one.pop("claimed", None)
    if found:
        _write(notices)
    return found


def take(now: datetime.datetime = None) -> list:
    """Every notice not sent and not claimed by another session, oldest first, claimed for CLAIM_SECONDS.

    A notice is "sent" only when mark_sent says a channel carried it, so a session that ends mid-way (a scheduled run
    exits when its turn ends) leaves the rest to be sent: their claim runs out and the next session takes them.
    """
    now = now or datetime.datetime.now()
    notices = _read()

    def free(one: dict) -> bool:
        if one.get("sent"):
            return False
        try:
            return (now - datetime.datetime.fromisoformat(one["claimed"])).total_seconds() > CLAIM_SECONDS
        except (KeyError, ValueError):
            return True

    waiting = [n for n in notices if free(n)]
    if waiting:
        for one in waiting:
            one["claimed"] = now.isoformat(timespec="seconds")
        _write(notices)
    return [{k: v for k, v in n.items() if k not in ("sent", "claimed")} for n in waiting]
