"""Reads and checks an automation's brief, the contract "automation v1" (design automations.md, "The contract").

What is in this file:
- is_automation: whether a brief is an automation's (its version line), not a research brief.
- parse: the brief's parts as values code uses (name, criteria, Never, Bring back, When, Size, Access, Topic).
- problems: every part still missing or malformed, in plain words ([] when the brief is complete).

brief.py check calls this for a brief with the version line; automate.py and run.py read briefs only through parse.
Why one reader: a brief is a contract people rely on (bank page "Hyrum's Law"); it is only added to, never reshaped.
"""

import datetime
import re

import brief as brief_gate
import settings

NAME = re.compile(r"^# Automation:\s*(.+?)\s*$", re.M)
NAME_SHAPE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
TIME = re.compile(r"^\s*-\s*(\d{1,2}):(\d{2})(?:\s+(.+?))?\s*$")
FIELD = re.compile(r"^\s*([A-Za-z][A-Za-z ]*?)\s*:\s*(.+?)\s*$")
UNTIL = re.compile(r"\(until (\d{4}-\d{2}-\d{2})\)", re.I)
PAUSED = re.compile(r"\(paused\)", re.I)
LINK = re.compile(r"^https?://[^\s/]+")


def _values() -> dict:
    return settings.load()


def is_automation(text: str) -> bool:
    """True when the brief carries the automation version line."""
    line = _values()["automations"]["version_line"]
    return any(row.strip() == line for row in text.splitlines())


def _lines(part: str) -> list:
    """The lines of a part that say something, without "- " in front."""
    found = []
    for line in part.splitlines():
        line = line.strip()
        if line and not line.startswith("|"):
            found.append(line[2:].strip() if line.startswith("- ") else line)
    return found


def _fields(part: str) -> dict:
    """"Name: value" lines of a part, by lower-case name."""
    found = {}
    for line in part.splitlines():
        match = FIELD.match(line)
        if match:
            found[match.group(1).strip().lower()] = match.group(2)
    return found


def _int(text, default=None):
    try:
        return int(str(text).strip())
    except (TypeError, ValueError):
        return default


def size_ceiling(size: str, values: dict) -> int:
    """The token ceiling a Size part names: a depth with a token_ceiling, or a number of tokens; 0 when neither."""
    word = size.strip().split("\n")[0].strip().lower().replace(",", "").replace("_", "")
    depth = values["depths"].get(word)
    if isinstance(depth, dict) and depth.get("token_ceiling"):
        return int(depth["token_ceiling"])
    number = re.fullmatch(r"(\d+)\s*(k|m)?(?:\s*tokens)?", word)
    if not number:
        return 0
    return int(number.group(1)) * {"k": 1_000, "m": 1_000_000}.get(number.group(2) or "", 1)


def never_entries(part: str, day: datetime.date) -> list:
    """The Never entries in force on a day: not paused and not past their end date."""
    found = []
    for line in _lines(part):
        until = UNTIL.search(line)
        if PAUSED.search(line) or (until and until.group(1) < day.isoformat()):
            continue
        found.append(PAUSED.sub("", UNTIL.sub("", line)).strip())
    return found


def parse(text: str, day: datetime.date = None) -> dict:
    """The brief as values. Call problems first: parse does not judge, it reads what is there."""
    values = _values()
    auto = values["automations"]
    day = day or datetime.date.today()
    found = brief_gate.parts(text)
    name = NAME.search(text)
    bring = _fields(found.get("Bring back", ""))
    times = []
    for line in found.get("When", "").splitlines():
        match = TIME.match(line)
        if match:
            days = [d.strip().lower()[:3] for d in re.split(r"[,\s]+", match.group(3) or "") if d.strip()]
            times.append({"hour": int(match.group(1)), "minute": int(match.group(2)), "days": days})
    topic = found.get("Topic", "").strip()
    access = []
    for row in brief_gate.table_rows(found.get("Access", "")):
        row = row + [""] * (3 - len(row))
        access.append({"source": row[0], "link": row[1], "way": row[2].strip().lower()})
    return {
        "name": name.group(1).strip() if name else "",
        "words": found.get("Your words", ""),
        "look_for": _lines(found.get("Look for", "")),
        "where": _lines(found.get("Where", "")),
        "criteria": [{"name": row[0], "weight": float(row[1]) if _number(row[1]) else 0.0}
                     for row in brief_gate.table_rows(found.get("Worth it", "")) if len(row) >= 2],
        "never": never_entries(found.get("Never", ""), day),
        "count": _int(bring.get("count"), 0),
        "minimum_score": float(bring["minimum score"]) if _number(bring.get("minimum score")) else float(
            auto["minimum_score"]),
        "most_per_category": _int(bring.get("most per category"), auto["most_per_category"]),
        "categories": [c.strip() for c in bring.get("categories", "").split(",") if c.strip()],
        "times": times,
        "ceiling": size_ceiling(found.get("Size", ""), values),
        "access": access,
        "report_to": found.get("Report to", ""),
        "topic": "" if topic.lower().rstrip(".") in ("", "none") else topic.splitlines()[0].strip(),
    }


def _number(text) -> bool:
    try:
        return float(str(text).strip()) >= 0
    except (TypeError, ValueError):
        return False


def problems(text: str) -> list:
    """Every part of an automation brief still missing or malformed, in plain words; [] when complete."""
    values = _values()
    auto = values["automations"]
    template = (settings.PLUGIN_ROOT / auto["template"]).read_text(encoding="utf-8")
    found = brief_gate.parts(text)
    missing = []
    if not is_automation(text):
        missing.append(f'no version line "{auto["version_line"]}"')
    for heading in brief_gate.parts(template):
        if heading in auto["optional_parts"]:
            continue
        if heading not in found:
            missing.append(f"part missing: {heading}")
        elif not found[heading]:
            missing.append(f"part empty: {heading}")
    marker = values["brief"]["unfilled_marker"].lower()
    for number, line in enumerate(text.splitlines(), start=1):
        if marker in line.lower():
            missing.append(f"line {number} still to fill: {line.strip()}")
    if missing:
        return missing
    brief = parse(text)
    if not NAME_SHAPE.match(brief["name"]):
        missing.append(f'name "{brief["name"]}": use lower-case letters, digits and dashes (it names a folder)')
    if not brief["criteria"] or any(c["weight"] <= 0 or not c["name"] for c in brief["criteria"]):
        missing.append("Worth it: needs a table of criteria, each with a weight above 0")
    if brief["count"] < 1:
        missing.append('Bring back: needs "Count: <n>", 1 or more')
    if not 0 <= brief["minimum_score"] <= 10:
        missing.append("Bring back: Minimum score must be 0 to 10")
    if brief["most_per_category"] is None or brief["most_per_category"] < 1:
        missing.append("Bring back: Most per category must be 1 or more")
    times = [line for line in found["When"].splitlines() if line.strip().startswith("-")]
    if not brief["times"] or len(brief["times"]) != len(times):
        missing.append('When: every line must be "- HH:MM", optionally followed by days such as mon,wed')
    for one in brief["times"]:
        if one["hour"] > 23 or one["minute"] > 59:
            missing.append(f"When: {one['hour']}:{one['minute']:02d} is not a time")
        wrong = [d for d in one["days"] if d not in auto["days"]]
        if wrong:
            missing.append(f"When: unknown day {', '.join(wrong)} (use {', '.join(auto['days'])})")
    if brief["ceiling"] <= 0:
        missing.append("Size: name a depth with a token ceiling (ultra-light) or a number of tokens")
    if not brief["access"]:
        missing.append("Access: needs a table row per source")
    for row in brief["access"]:
        if not LINK.match(row["link"]):
            missing.append(f"Access: {row['source'] or 'a row'} needs a link starting https://")
        if row["way"] not in auto["ways"]:
            missing.append(f"Access: {row['source'] or 'a row'}: way must be {', '.join(auto['ways'])}")
    if "hub" not in brief["report_to"].lower():
        missing.append('Report to: "hub notice" (the only way this version reports)')
    return missing


def domains(brief: dict, way: str = "web") -> list:
    """The host names of the Access rows read this way, each once, in order: the only pages a run may fetch."""
    hosts = []
    for row in brief["access"]:
        match = LINK.match(row["link"])
        host = match.group(0).split("://", 1)[1].lower() if match else ""
        if row["way"] == way and host and host not in hosts:
            hosts.append(host)
    return hosts
