"""The claim check and the final audit, as files for a fresh checker (run.md, section 3, steps 5 and 8).

Commands (from any folder; <topic> is a folder under the research_root setting):
  "<python>" "<plugin>/scripts/claims.py" input <topic> <report> <helper>
      Writes notes/<report>/claim-check/<helper>-input.md: each of the helper's notes with its claim, words and
      context only (what the checker judges against). Prints the path.
  "<python>" "<plugin>/scripts/claims.py" apply <topic> <report> <checker table>
      Lays the checker's new claims (rows marked CLAIM) over the notes; runs checks 1-3 on them; prints the count.
      First copies each changed facts file to <file>.orig (the helper's original claims); later rounds
      keep their own copy as <file>.orig2, .orig3 and so on.
  "<python>" "<plugin>/scripts/claims.py" audit <topic> <report> [--seed N]
      Writes notes/<report>/claim-check/audit-input.md: audit_size notes picked at random, with the cited lines
      around them. Prints the path and the seed.
  "<python>" "<plugin>/scripts/claims.py" count <audit table>
      Prints the audit line for the report: "<OK> of <n> claims say only what their words show (audit <date>)".
"""

import datetime
import pathlib
import random
import re
import sys

import prepare
import settings


def research(topic: str, report: str) -> prepare.Research:
    """One research report, read once."""
    return prepare.Research(pathlib.Path(settings.load()["research_root"]).expanduser() / topic, report)


def check_folder(found: prepare.Research) -> pathlib.Path:
    """Where the claim check's files live."""
    folder = found.notes_dir / "claim-check"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def write_input(found: prepare.Research, helper: str) -> pathlib.Path:
    """The helper's notes with claim, words and context only."""
    out = [f"# Claim check input: {helper}", ""]
    for note in found.notes:
        if note["_helper"] != helper:
            continue
        out += [f"## {note['id']}", "claim: " + note.get("claim", ""), "words: " + note.get("words", "")]
        if note.get("context"):
            out.append("context: " + note["context"])
        out.append("")
    path = check_folder(found) / f"{helper}-input.md"
    path.write_text("\n".join(out), encoding="utf-8")
    return path


def apply(found: prepare.Research, table: pathlib.Path) -> tuple:
    """Lays new claims (and any context) from a checker's table over the notes; gives (applied, not located)."""
    fixes = {}
    for _, body in prepare.table_rows(table.read_text(encoding="utf-8")):
        for cells in body:
            cells = cells + [""] * (5 - len(cells))
            if cells[0] in found.by_id and cells[1].strip().upper() in ("CLAIM", "CONTEXT") and cells[2].strip():
                fixes[cells[0]] = cells
    for path in sorted({found.by_id[i]["_file"] for i in fixes}):
        original = path.read_text(encoding="utf-8")
        backup = path.with_name(path.name + ".orig")  # the helper's own claims; a later round gets .orig2, .orig3
        number = 1
        while backup.exists():
            number += 1
            backup = path.with_name(f"{path.name}.orig{number}")
        backup.write_text(original, encoding="utf-8")
        lines, out, current = original.split("\n"), [], None
        for line in lines:
            heading = prepare.HEADING.match(line)
            if heading:
                current = fixes.get(heading.group(1))
            if current and line.startswith("claim:"):
                line = "claim:    " + current[2].strip()
            if current and current[3].strip() and line.startswith(("context:", "context lines:")):
                continue
            out.append(line)
            if current and current[3].strip() and line.startswith("lines:"):
                out += ['context:  "' + current[3].strip().strip('"') + '"', "context lines: " + current[4].strip()]
        path.write_text("\n".join(out), encoding="utf-8")
    again = prepare.Research(found.topic, found.report)
    notes = [again.by_id[i] for i in fixes]
    lost = sum(1 for note in notes if prepare.note_checks(again, note)
               and note.get("_status") != prepare.PREP["located"])
    return len(fixes), lost


def write_audit(found: prepare.Research, seed: int) -> pathlib.Path:
    """audit_size random notes with the cited lines around them."""
    size = min(settings.load()["audit_size"], len(found.notes))
    out = ["# Claim audit input", "", f"{size} notes picked at random (seed {seed}).", ""]
    for note in random.Random(seed).sample(found.notes, size):
        text = found.text(note.get("file", "")) or ""
        span = prepare.line_span(note) or (1, 1)
        lines = text.split("\n")
        around = "\n".join(lines[max(0, span[0] - 3):span[1] + 2])[:900]
        out += [f"## {note['id']}", "claim: " + note.get("claim", ""), "words: " + note.get("words", "")]
        if note.get("context"):
            out.append("context: " + note["context"])
        out += [f"file: {note.get('file')} lines {note.get('lines')}", "~~~", around, "~~~", ""]
    path = check_folder(found) / "audit-input.md"
    path.write_text("\n".join(out), encoding="utf-8")
    return path


def count(table: pathlib.Path) -> str:
    """The audit line for the report's "How far to trust this"."""
    verdicts = [cells[1].strip().upper() for _, body in prepare.table_rows(table.read_text(encoding="utf-8"))
                for cells in body if len(cells) > 1]
    good = sum(1 for verdict in verdicts if verdict == "OK")
    return (f"{good} of {len(verdicts)} claims picked at random say only what their words show "
            f"(fresh audit, {datetime.date.today().isoformat()})")


def main(arguments: list) -> int:
    """Runs a command; gives the exit code."""
    if not arguments or arguments[0] not in ("input", "apply", "audit", "count"):
        print(__doc__)
        return 2
    if arguments[0] == "count":
        print(count(pathlib.Path(arguments[1])))
        return 0
    found = research(arguments[1], arguments[2])
    if arguments[0] == "input":
        print(write_input(found, arguments[3]))
    elif arguments[0] == "apply":
        applied, lost = apply(found, pathlib.Path(arguments[3]))
        print(f"{applied} claims replaced, {lost} not located")
        return 1 if lost else 0
    else:
        seed = int(arguments[arguments.index("--seed") + 1]) if "--seed" in arguments else random.randrange(10 ** 6)
        print(write_audit(found, seed), f"seed {seed}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
