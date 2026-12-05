"""Checks a research brief before any search starts (the research skill,
.claude/skills/research/SKILL.md, step 1).

Why: "if the template is not complete again, the research will
not be proper… The human part should be until the template is finalized
and confirmation and then it's automatic."

Command (run from the project folder):
  "<python>" "<plugin>/scripts/brief.py" check <brief.md>
      A brief with the line "automation v1" is an automation's brief and is checked against its own template
      (automation_brief.py); exit 0 with "Automation brief complete: …", else 1 naming each problem.
      Exits 0 with "Brief complete: …" when every part is filled and the person's
      go is written in the Approval part. Exits 1 otherwise, naming each
      part still missing; when only the approval is missing it says the
      brief is ready to show the person for their go.

A brief is complete when it has every "## " part the template has, no
part is empty, nothing still says the unfilled marker, every question has
its words, a "done when" and enough different routes, every coin names
its source and question, the number of coins is in range, and the
Approval part has a date and the person's words in quotes. The template's path
and every number come from the plugin's settings, part "brief".
"""

import pathlib
import re
import sys

import settings

RESEARCH = settings.load()["brief"]
FENCE = "```"
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
QUOTED = re.compile(r'"[^"]+"')


def parts(text: str) -> dict:
    """The brief's "## " parts: {heading: the text under it}."""
    found = {}
    heading = None
    in_code = False
    for line in text.splitlines():
        if line.strip().startswith(FENCE):
            in_code = not in_code
        if line.startswith("## ") and not in_code:
            heading = line[3:].strip()
            found[heading] = []
        elif heading is not None:
            found[heading].append(line)
    return {name: "\n".join(lines).strip() for name, lines in found.items()}


def table_rows(text: str) -> list:
    """The rows of the tables in a part, without heading rows and dashes
    rows: each row is a list of its cells."""
    rows = []
    heading_next = True
    for line in text.splitlines():
        if not line.strip().startswith("|"):
            heading_next = True
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if heading_next:
            heading_next = False
        elif not all("-" in cell and set(cell) <= set("-: ")
                     for cell in cells):
            rows.append(cells)
    return rows


def _blank(cell: str) -> bool:
    """A cell with no letter or digit in it ("", "-", "…") is blank."""
    return not any(letter.isalnum() for letter in cell)


def problems(brief: str, template: str) -> list:
    """Every part still missing from the brief, in plain words ([] when
    it is complete). Approval problems come last and start with the
    Approval part's name."""
    found = parts(brief)
    missing = []
    for heading in parts(template):
        if heading not in found:
            missing.append(f"part missing: {heading}")
        elif not found[heading]:
            missing.append(f"part empty: {heading}")
    marker = RESEARCH["unfilled_marker"].lower()
    approval = found.get(RESEARCH["approval_part"], "")
    for number, line in enumerate(brief.splitlines(), start=1):
        if marker in line.lower() and line.strip() not in approval:
            missing.append(f"line {number} still to fill: {line.strip()}")
    missing.extend(_question_problems(found))
    missing.extend(_coin_problems(found))
    missing.extend(_approval_problems(approval))
    return missing


def _approval_problems(approval: str) -> list:
    """the person's go: a date and their words in quotes, nothing left to fill."""
    name = RESEARCH["approval_part"]
    if RESEARCH["unfilled_marker"].lower() in approval.lower():
        return [f"{name}: the person has not said go yet"]
    if not DATE.search(approval) or not QUOTED.search(approval):
        return [f"{name}: needs the date and the person's words in quotes"]
    return []


def _question_problems(found: dict) -> list:
    """Each question needs a "done when" and enough routes."""
    rows = table_rows(found.get(RESEARCH["questions_part"], ""))
    if not rows:
        return ["no questions"]
    least = RESEARCH["min_routes_per_question"]
    missing = []
    for row in rows:
        row = row + [""] * (4 - len(row))
        name = row[0]
        if _blank(row[1]):
            missing.append(f"{name}: no question")
        if _blank(row[2]):
            missing.append(f"{name}: no \"done when\"")
        routes = {route.strip().lower()
                  for route in re.split("[,;]", row[3]) if route.strip()}
        if len(routes) < least:
            missing.append(f"{name}: {len(routes)} routes, needs {least}")
    return missing


def _coin_problems(found: dict) -> list:
    """Each coin names its source and question; their number is in
    range."""
    rows = table_rows(found.get(RESEARCH["coins_part"], ""))
    missing = [f"coin {number}: needs its source and question"
               for number, row in enumerate(rows, start=1)
               if len(row) < 2 or _blank(row[0]) or _blank(row[1])]
    fewest, most = RESEARCH["coins_min"], RESEARCH["coins_max"]
    if not fewest <= len(rows) <= most:
        missing.append(f"{len(rows)} coins, needs {fewest} to {most}")
    return missing


def _check_automation(text: str) -> int:
    """The automation brief check ("automation v1"); gives the exit code."""
    import automation_brief
    missing = automation_brief.problems(text)
    if missing:
        print("Automation brief not complete:")
        for problem in missing:
            print(f"- {problem}")
        return 1
    found = automation_brief.parse(text)
    print(f"Automation brief complete: {found['name']}, {len(found['access'])} sources, "
          f"{len(found['times'])} run times.")
    for note in automation_brief.notes(found):
        print(f"note: {note}")
    return 0


def main(arguments: list) -> int:
    """Runs the check; gives the exit code."""
    if len(arguments) != 2 or arguments[0] != "check":
        print(__doc__)
        return 2
    brief = pathlib.Path(arguments[1])
    if not brief.is_file():
        print(f"no brief at {brief}")
        return 1
    text = brief.read_text(encoding="utf-8")
    import automation_brief  # here, not at the top: automation_brief reads parts() from this file
    if automation_brief.is_automation(text):
        return _check_automation(text)
    template = settings.PLUGIN_ROOT / RESEARCH["template"]
    missing = problems(text, template.read_text(encoding="utf-8"))
    approval = RESEARCH["approval_part"]
    if missing and all(item.startswith(approval) for item in missing):
        print(f"Brief ready for the person's go: only {approval} is left.")
        return 1
    if missing:
        print("Brief not complete:")
        for problem in missing:
            print(f"- {problem}")
        return 1
    found = parts(text)
    questions = len(table_rows(found[RESEARCH["questions_part"]]))
    coins = len(table_rows(found[RESEARCH["coins_part"]]))
    print(f"Brief complete: {questions} questions, {coins} coins.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
