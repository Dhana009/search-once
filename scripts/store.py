"""Where each automation's files live, and its state (design automations.md, "Data storage").

<automations folder>/<name>/: brief.md (the contract), state.json (on or off, research root, last run, last result,
the approved trial), seen.json, today.json, changes.jsonl (each change the person agreed in a talk: when, what
changed, the summary), runs/<run>/ (run-log.md, candidates.json). Every write is whole, then
moved into place, so a crash never leaves half a state.
"""

import json
import pathlib

import settings

STATE = "state.json"


def folder(name: str) -> pathlib.Path:
    """An automation's folder."""
    return settings.automations_folder() / name


def names() -> list:
    """Every automation that has a brief, by name."""
    root = settings.automations_folder()
    return sorted(p.parent.name for p in root.glob("*/brief.md")) if root.is_dir() else []


def brief_path(name: str) -> pathlib.Path:
    return folder(name) / "brief.md"


def state(name: str) -> dict:
    """The automation's state; {} when it has none yet."""
    try:
        found = json.loads((folder(name) / STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def save_state(name: str, values: dict) -> None:
    """Writes the whole state."""
    path = folder(name) / STATE
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".json.part")
    part.write_text(json.dumps(values, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    part.replace(path)


def update(name: str, **changes) -> dict:
    """Lays changes over the state and writes it; gives the new state."""
    values = state(name)
    values.update(changes)
    save_state(name, values)
    return values
