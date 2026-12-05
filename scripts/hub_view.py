"""What search-once's tab in plugboard's panel shows: the day's tokens and runs, the latest run, the recent topics.

Command (from the session's folder, as a relative research_root is read against it):
  "<python>" "<plugin>/scripts/hub_view.py"
      Prints one JSON object: {"today": {"tokens", "cap", "runs"}, "latest": {"topic", "report", "state", "started",
      "tokens"} or null, "topics": [names]}. A run's state is "going" (no end line yet), "done" or "stopped"; "report"
      is the run's name without the date runlog.py adds; "started" is its start, as runlog.py wrote it. "topics" are
      the topics with a front door (notes/<run>/index.md), the most recently changed first, each once. The counts come
      from runlog.py, so the tab and the daily cap never disagree.

Why: hooks/hub.tsx draws the tab but never reads the settings itself; this script is the one reader (requirements
R14). The install's own state is read by hub.tsx from install.state, since before the install there is no Python.
The tab is kept short on purpose (decision 0018 in DJ's learning-mode: one line per thing, no file paths).
"""

import datetime
import json
import re
import sys

import runlog
import settings

DATED = re.compile(r"^(.*)-\d{8}-\d{6}$")


def run_state(text: str) -> str:
    """going, done or stopped, from a run log's end line."""
    ended = [line[len(runlog.END):] for line in text.splitlines() if line.startswith(runlog.END)]
    if not ended:
        return "going"
    return "done" if ended[0].startswith("done") else "stopped"


def runs() -> list:
    """Every run as (started, topic, run name, log text), newest first."""
    found = []
    for log in runlog.base().glob("*/notes/*/run-log.md"):
        text = log.read_text(encoding="utf-8")
        start = runlog.STARTED.search(text)
        if start:
            found.append((start.group(1), log.parents[2].name, log.parent.name, text))
    return sorted(found, key=lambda one: one[0], reverse=True)


def topics(limit: int) -> list:
    """The topics with a front door, the most recently changed first, each once."""
    doors = sorted(runlog.base().glob("*/notes/*/index.md"), key=lambda path: path.stat().st_mtime, reverse=True)
    names = []
    for door in doors:
        if door.parents[2].name not in names:
            names.append(door.parents[2].name)
    return names[:limit]


def view(day: datetime.date) -> dict:
    """Everything the tab shows."""
    values = settings.load()
    every = runs()
    latest = None
    if every:
        started, topic, name, text = every[0]
        dated = DATED.match(name)
        latest = {"topic": topic, "report": dated.group(1) if dated else name, "state": run_state(text),
                  "started": started, "tokens": runlog.used(text)}
    return {"today": {"tokens": runlog.today_sum(day), "cap": values["daily_cap_tokens"],
                      "runs": sum(1 for started, *_ in every if started.startswith(day.isoformat()))},
            "latest": latest, "topics": topics(values["hub"]["topics"])}


def main() -> int:
    """Prints the view as JSON."""
    print(json.dumps(view(datetime.date.today())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
