"""Reads and checks an automation's brief, the contract "automation v1" (design automations.md, "The contract").

What is in this file:
- is_automation: whether a brief is an automation's (its version line), not a research brief.
- parse: the brief's parts as values code uses (name, criteria, Never, Bring back, When, Size, Access, Topic, the
  optional Message plan in the person's words or the example plan their Message style names, and the optional Copy to
  folder).
- copy_folder / copy_problem: the Copy to folder, and why it cannot be used (not a full path, inside the plugin).
- problems: every part still missing or malformed, in plain words ([] when the brief is complete).
- changed_parts, changed_rows, cost_changes: what an agreed change alters, which sources to check again, and what
  makes it cost more (automate.py add --agreed).

brief.py check calls this for a brief with the version line; automate.py and run.py read briefs only through parse.
Why one reader: a brief is a contract people rely on (bank page "Hyrum's Law"); it is only added to, never reshaped.
"""

import datetime
import pathlib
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
LINK_ANYWHERE = re.compile(r"[a-z][a-z0-9+.-]*://", re.I)
ACTOR = re.compile(r"^[A-Za-z0-9][\w.-]*/[\w.-]+$")
# The Access columns, in their first order: a table without a header row of these names is read in this order.
ACCESS_COLUMNS = ("source", "link", "way", "query", "actor")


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


def access_rows(part: str) -> list:
    """The Access table as rows {source, link, way, query, actor}, by the header's column names (any order; Query and
    Actor are optional, Way defaults to auto). A header that names none of them is read in ACCESS_COLUMNS order."""
    header = None
    for line in part.splitlines():
        if line.strip().startswith("|"):
            header = [cell.strip().lower() for cell in line.strip().strip("|").split("|")]
            break
    if not header or not set(header) & set(ACCESS_COLUMNS):
        header = list(ACCESS_COLUMNS)
    rows = []
    for cells in brief_gate.table_rows(part):
        found = dict(zip(header, cells))
        row = {column: found.get(column, "").strip() for column in ACCESS_COLUMNS}
        row["way"] = row["way"].lower() or "auto"
        rows.append(row)
    return rows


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
    asked = " ".join(found.get("Message style", "").split()).lower().rstrip(".")
    style = asked.split()[0] if asked else auto["message_plan"]  # a name not in message_plans is named by check
    access = access_rows(found.get("Access", ""))
    return {
        "name": name.group(1).strip() if name else "",
        "words": found.get("Your words", ""),
        "look_for": _lines(found.get("Look for", "")),
        "where": _lines(found.get("Where", "")),
        "criteria": [{"name": row[0], "weight": float(row[1]) if _number(row[1]) else 0.0}
                     for row in brief_gate.table_rows(found.get("Worth it", "")) if len(row) >= 2],
        "never": never_entries(found.get("Never", ""), day),
        "style": style,
        "plan": " ".join(found.get("Message plan", "").split()),
        "always": [line.lstrip("- ").strip().lower() for line in _lines(found.get("Always list", ""))],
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
        "copy_to": copy_folder(found.get("Copy to", "")),
    }


def copy_folder(part: str) -> str:
    """The Copy to part's folder (its first line that says something), or "" for none."""
    lines = _lines(part)
    first = lines[0].strip().strip("`") if lines else ""
    return "" if first.lower().rstrip(".") in ("", "none") else first


def copy_problem(folder: str) -> str:
    """Why a Copy to folder cannot be used, or "": it must be a full path (~ allowed) and outside the plugin's folder,
    which an update or uninstall replaces."""
    if not folder:
        return ""
    path = pathlib.Path(folder).expanduser()
    if not path.is_absolute():
        return f"Copy to: {folder} is not a full path (such as ~/Documents/briefings or C:\\Users\\you\\Briefings)"
    try:
        path.resolve().relative_to(settings.PLUGIN_ROOT.resolve())
        return f"Copy to: {folder} is inside the plugin's folder, which an update replaces; choose another folder"
    except ValueError:
        return ""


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
        who = row["source"] or "a row"
        if row["link"] and not LINK.match(row["link"]):
            missing.append(f"Access: {who} needs a link starting https://")
        if not row["link"] and not row["query"]:
            missing.append(f"Access: {who} needs a link starting https://, or a Query for a topic to search")
        if row["way"] not in auto["ways"]:
            missing.append(f"Access: {who}: way must be {', '.join(auto['ways'])}")
        if row["actor"] and not ACTOR.match(row["actor"]):
            missing.append(f"Access: {who}: Actor must be an Apify actor's name, such as apidojo/tweet-scraper")
        if row["actor"] and row["way"] not in ("auto", "apify"):
            missing.append(f"Access: {who}: an Actor is used only with way auto or apify")
    if brief["style"] not in auto["message_plans"]:
        missing.append(f"Message style: {brief['style']} is not one of {', '.join(auto['message_plans'])} (or write "
                       f"the person's own Message plan instead)")
    missing.extend(_plan_problems(found.get("Message plan", ""), template, auto))
    if copy_problem(brief["copy_to"]):
        missing.append(copy_problem(brief["copy_to"]))
    if "hub" not in brief["report_to"].lower():
        missing.append('Report to: "hub notice" (the only way this version reports)')
    return missing


def _plan_problems(plan: str, template: str, auto: dict) -> list:
    """The optional Message plan: a few lines of plain words (no code, table or web address), at most
    message_plan_chars, and not the template's own explanation left in."""
    if not plan:
        return []
    if plan == brief_gate.parts(template).get("Message plan"):
        return ["Message plan: still the template's explanation; write the person's plan in their words, or leave the "
                "part out for the default"]
    found = []
    if len(plan) > auto["message_plan_chars"]:
        found.append(f"Message plan: {len(plan)} characters, at most {auto['message_plan_chars']}; say it in a few lines")
    if "```" in plan or any(line.strip().startswith("|") for line in plan.splitlines()) or LINK_ANYWHERE.search(plan):
        found.append("Message plan: plain words only (no code, table or web address)")
    return found


def _host(link: str) -> str:
    match = LINK.match(link or "")
    return match.group(0).split("://", 1)[1].lower() if match else ""


def domains(brief: dict, ways: tuple = ("web", "auto")) -> list:
    """The host names of the Access rows read these ways, each once, in order: the only pages a run may fetch."""
    hosts = []
    for row in brief["access"]:
        host = _host(row["link"])
        if row["way"] in ways and host and host not in hosts:
            hosts.append(host)
    return hosts


def changed_parts(old_text: str, new_text: str) -> list:
    """The parts (headings) whose text differs between two briefs, in the new brief's order, then removed ones."""
    old, new = brief_gate.parts(old_text), brief_gate.parts(new_text)
    found = [h for h in new if old.get(h) != new[h]]
    return found + [h for h in old if h not in new]


def _row_key(row: dict) -> tuple:
    return (row["source"].lower(), row["link"], row["query"])


def changed_rows(old: dict, new: dict) -> list:
    """The Access rows of the new brief that are new or changed (its link, query, way or actor), in order."""
    before = {_row_key(row): row for row in old["access"]}
    return [row for row in new["access"] if before.get(_row_key(row)) != row]


def _runs_a_week(brief: dict) -> int:
    return sum(len(one["days"]) or 7 for one in brief["times"])


def _paid(row: dict, brief: dict) -> bool:
    """A row that runs or may run on Apify, the person's own money: pinned, an Actor, or a signed-in site read auto
    with no neo row (automation_brief.notes)."""
    if row["way"] == "apify" or row["actor"]:
        return True
    host = _host(row["link"]).removeprefix("www.").removeprefix("m.")
    known = settings.load()["automations"]["login_hosts"]
    return (row["way"] == "auto" and not any(r["way"] == "neo" for r in brief["access"])
            and any(host == h or host.endswith("." + h) for h in known))


def cost_changes(old: dict, new: dict) -> list:
    """What makes the new brief cost more than the old, in plain words ([] when nothing does): a bigger Size, more runs
    a week, a source that may be read with Apify."""
    found = []
    if new["ceiling"] > old["ceiling"]:
        found.append(f"Size {old['ceiling']} to {new['ceiling']} tokens a run")
    if _runs_a_week(new) > _runs_a_week(old):
        found.append(f"{_runs_a_week(old)} to {_runs_a_week(new)} runs a week")
    before = {_row_key(row) for row in old["access"] if _paid(row, old)}
    for row in new["access"]:
        if _paid(row, new) and _row_key(row) not in before:
            found.append(f"{row['source'] or row['link']} may be read with Apify (the person's own credit)")
    return found


def notes(brief: dict) -> list:
    """What the person should know about a complete brief, not problems: a source read auto on a site that shows its
    content only to a signed-in person (automations.login_hosts), when no Access row uses neo."""
    if any(row["way"] == "neo" for row in brief["access"]):
        return []
    known = settings.load()["automations"]["login_hosts"]
    found = []
    for row in brief["access"]:
        host = _host(row["link"]).removeprefix("www.").removeprefix("m.")
        if row["way"] == "auto" and any(host == h or host.endswith("." + h) for h in known):
            found.append(f"{row['source']} ({host}) usually needs a sign-in, and no source here uses neo: it will be "
                         f"read with Apify if the key and budget allow, else skipped and named in the briefing")
    return found
