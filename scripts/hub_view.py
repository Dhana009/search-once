"""What search-once's tab in plugboard's panel shows: today's runs, their tokens, and the newest front doors.

Command (from the session's folder, as a relative research_root is read against it):
  "<python>" "<plugin>/scripts/hub_view.py"
      Prints one JSON object: {"research_root", "today": {"tokens", "cap", "runs": [{"topic", "run", "state",
      "tokens"}]}, "front_doors": [{"topic", "run", "path"}]}. A run's state is "going" (no end line yet), "done" or
      "stopped". The counts come from runlog.py, so the tab and the daily cap never disagree.

Why: hooks/hub.tsx draws the tab but never reads the settings itself; this script is the one reader (requirements
R14). The install's own state is read by hub.tsx from install.state, since before the install there is no Python.
"""

import datetime
import json
import sys

import runlog
import settings


def run_state(text: str) -> str:
    """going, done or stopped, from a run log's end line."""
    ended = [line[len(runlog.END):] for line in text.splitlines() if line.startswith(runlog.END)]
    if not ended:
        return "going"
    return "done" if ended[0].startswith("done") else "stopped"


def runs_on(day: datetime.date, limit: int) -> list:
    """The runs started on day, newest first."""
    found = []
    for log in runlog.base().glob("*/notes/*/run-log.md"):
        text = log.read_text(encoding="utf-8")
        start = runlog.STARTED.search(text)
        if not start or not start.group(1).startswith(day.isoformat()):
            continue
        found.append((start.group(1), {"topic": log.parents[2].name, "run": log.parent.name,
                                       "state": run_state(text), "tokens": runlog.used(text)}))
    return [run for _, run in sorted(found, key=lambda pair: pair[0], reverse=True)[:limit]]


def front_doors(limit: int) -> list:
    """The runs' front doors (<topic>/notes/<run>/index.md), the most recently changed first."""
    doors = sorted(runlog.base().glob("*/notes/*/index.md"), key=lambda path: path.stat().st_mtime, reverse=True)
    return [{"topic": door.parents[2].name, "run": door.parent.name, "path": door.resolve().as_posix()}
            for door in doors[:limit]]


def view(day: datetime.date) -> dict:
    """Everything the tab shows."""
    values = settings.load()
    shown = values["hub"]
    return {"research_root": runlog.base().resolve().as_posix(),
            "today": {"tokens": runlog.today_sum(day), "cap": values["daily_cap_tokens"],
                      "runs": runs_on(day, shown["runs"])},
            "front_doors": front_doors(shown["front_doors"])}


def main() -> int:
    """Prints the view as JSON."""
    print(json.dumps(view(datetime.date.today())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
