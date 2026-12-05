"""Checks that a finished research keeps its promises (research-output v1).

The design: docs/designs/research-plugin/prepare.md, "The contract" and
"The checks code runs". Why: "all these things have to get back
to the source ... because the source is ultimate truth".

Commands (run from the project folder; <topic> is a folder under
the research_root setting, <report> the report's name):
  "<python>" "<plugin>/scripts/prepare.py" check <topic> <report>
      All 12 checks. Writes what only code writes (each note's status and
      page, the count lines), prints one line per failure and a last line
      for "How far to trust this". Exits 0 only when every check passes.
  "<python>" "<plugin>/scripts/prepare.py" check <topic> <report> --round
      Checks 1-4, 8, 9 and 10, for the end of a round.
  "<python>" "<plugin>/scripts/prepare.py" source <topic> <report> <file>
      Checks 1-3 on every note from one saved source (its PDF's two texts
      count as one), once the helper has written that source's notes and
      while the source is still open. Only reports: it never writes the
      facts file, which the helper is still writing (pilot step 3a; the owner
      chose "a", 2026-12-05).
  "<python>" "<plugin>/scripts/prepare.py" note <topic> <report> <id>…
      The same, for the notes named (to re-check a note after fixing it).

It points out problems like a spell-checker; it changes only the fields and
lines code owns. Every name and word it looks for comes from
the plugin's settings, part "prepare" (scripts/settings.py).
"""

import datetime
import pathlib
import re
import sys

import settings

PREP = settings.load()["prepare"]
ROUND_CHECKS = (1, 2, 3, 4, 8, 9, 10)
NOTE_CHECKS = (1, 2, 3)
HEADING = re.compile(r"^###\s+(\S+)\s*$")
FIELD = re.compile(r"^([a-z][a-z ]*?):\s?(.*)$")
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
QUOTE = re.compile(r'"([^"\n]{3,})"|“([^”\n]{3,})”')
CITE = re.compile(r"\[([A-Za-z0-9-]+-\d+(?:\s*,\s*[A-Za-z0-9-]+-\d+)*)\]")
C_NUMBER = re.compile(r"\bC\d+(?:\.\d+)*")
Q_NUMBER = re.compile(r"\bQ\d+(?:-Q?\d+)?")
IDEA_LINE = re.compile(r"^-\s+(C\d+(?:\.\d+)*)\s+(.*)$")
REPORT_IDEA = re.compile(r"^\*\*(C\d+(?:\.\d+)*)\s+(.+?)\*\*")
FENCE = "```"


def flat(text: str) -> str:
    """Runs of spaces, line breaks and page breaks as one space."""
    return " ".join(text.split())


def unquote(value: str) -> str:
    """A field's value without the quotes around it."""
    value = value.strip()
    pairs = (('"', '"'), ("“", "”"))
    for first, last in pairs:
        if len(value) >= 2 and value[0] == first and value[-1] == last:
            return value[1:-1]
    return value


class Research:
    """One research report inside one topic folder, read once."""

    def __init__(self, topic: pathlib.Path, report: str):
        self.topic = topic
        self.report = report
        self.notes_dir = topic / PREP["notes_folder"] / report
        self.facts_dir = self.notes_dir / PREP["facts_folder"]
        self.report_file = topic / (report + ".md")
        self.index_file = self.notes_dir / PREP["front_door"]
        self.sources = topic / PREP["sources_folder"]
        self.notes = []
        self._texts = {}
        for path in sorted(self.facts_dir.glob("*.md")):
            if path.name != PREP["facts_readme"]:
                self.notes.extend(read_notes(path))
        self.by_id = {}
        for note in self.notes:
            self.by_id.setdefault(note["id"], note)

    def text(self, relative: str):
        """A saved file's text, or None when there is no such file."""
        if relative not in self._texts:
            path = self.topic / relative
            self._texts[relative] = (path.read_text(encoding="utf-8",
                                                    errors="replace")
                                     if path.is_file() else None)
        return self._texts[relative]


def read_notes(path: pathlib.Path) -> list:
    """Every fact note in one helper's facts file, in file order.

    A note is a "### <id>" heading and its "field: value" lines; the field
    names are the contract's (settings "fields").
    """
    notes = []
    note = None
    for number, line in enumerate(path.read_text(encoding="utf-8")
                                  .splitlines()):
        heading = HEADING.match(line)
        if heading:
            note = {"id": heading.group(1), "_file": path, "_line": number,
                    "_helper": path.stem}
            notes.append(note)
            continue
        field = FIELD.match(line)
        if note is not None and field and field.group(1) in PREP["fields"]:
            note[field.group(1)] = field.group(2).strip()
    return notes


def line_span(note: dict):
    """The first and last cited line (1-based), or None when unreadable."""
    found = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+))?\s*", note.get("lines", ""))
    if not found:
        return None
    first = int(found.group(1))
    return first, int(found.group(2) or first)


def where(note: dict) -> str:
    """How a failure names the note."""
    return f"{note['id']} ({note['_file'].name})"


def check_words(research: Research, note: dict) -> list:
    """Check 1: the words occur within the cited lines."""
    text = research.text(note.get("file", ""))
    if text is None:
        return [f"1 words: {where(note)}: no saved file {note.get('file')}"]
    span = line_span(note)
    lines = text.split("\n")
    if span is None or span[0] < 1 or span[1] > len(lines):
        return [f"1 words: {where(note)}: lines '{note.get('lines')}' "
                f"are not in the file"]
    cited = flat("\n".join(lines[span[0] - 1:span[1]]))
    words = flat(unquote(note.get("words", "")))
    if not words or words not in cited:
        return [f"1 words: {where(note)}: the words are not on lines "
                f"{note.get('lines')}"]
    return []


def check_context(research: Research, note: dict) -> list:
    """Check 1, for the optional context: the words that give the main
    words their meaning (a table's header row, the defining sentence)
    occur within the context lines (pilot Result 6: a claim may lean on
    them, so they are pinned and checked like the words)."""
    context = flat(unquote(note.get("context", "")))
    if not context:
        return []
    text = research.text(note.get("file", ""))
    if text is None:
        return []
    span = line_span({"lines": note.get("context lines", "")})
    lines = text.split("\n")
    if span is None or span[0] < 1 or span[1] > len(lines):
        return [f"1 words: {where(note)}: context lines "
                f"'{note.get('context lines')}' are not in the file"]
    if context not in flat("\n".join(lines[span[0] - 1:span[1]])):
        return [f"1 words: {where(note)}: the context is not on lines "
                f"{note.get('context lines')}"]
    return []


def check_one_place(research: Research, note: dict) -> list:
    """Check 2: before + words + after occurs exactly once in the file."""
    text = research.text(note.get("file", ""))
    if text is None:
        return []
    parts = [flat(unquote(note.get(part, "")))
             for part in ("before", "words", "after")]
    if not parts[1]:
        return [f"2 one place: {where(note)}: no words"]
    # The parts meet with or without a space between them, so words may
    # start or end next to punctuation, Markdown or JSON text (pilot step
    # 3b: four helpers could not quote a number beside a comma).
    pattern = r"\s?".join(re.escape(part) for part in parts if part)
    count = len(re.findall(pattern, flat(text)))
    if count != 1:
        return [f"2 one place: {where(note)}: before + words + after found "
                f"{count} times, needs exactly once"]
    return []


def page_of(research: Research, note: dict) -> str:
    """The PDF page of the first cited line, from the page breaks the text
    extractor wrote; "" for a file with no page breaks."""
    text = research.text(note.get("file", ""))
    span = line_span(note)
    if text is None or span is None or "\f" not in text:
        return ""
    lines = text.split("\n")
    before = "\n".join(lines[:span[0] - 1])
    starts = len(lines[span[0] - 1]) - len(lines[span[0] - 1].lstrip("\f"))
    return str(before.count("\f") + starts + 1)


def check_page(research: Research, note: dict) -> list:
    """Check 3: code writes the page; a different page a helper wrote is
    listed, and code's page wins."""
    page = page_of(research, note)
    written = note.get("page", "").strip()
    note["_page"] = page
    if written and written != page:
        return [f"3 page: {where(note)}: page {written} written, the page "
                f"breaks say {page or 'none'}; code's page kept"]
    return []


def note_checks(research: Research, note: dict) -> list:
    """Checks 1-3 on one note; sets the status code writes."""
    failures = (check_words(research, note) + check_context(research, note)
                + check_one_place(research, note))
    note["_status"] = PREP["not_located"] if failures else PREP["located"]
    return failures + check_page(research, note)


def write_code_fields(research: Research) -> None:
    """Writes each note's status and page, the two fields only code
    writes, into the facts files."""
    for path in sorted({note["_file"] for note in research.notes}):
        lines = path.read_text(encoding="utf-8").split("\n")
        notes = sorted((n for n in research.notes if n["_file"] == path),
                       key=lambda n: n["_line"], reverse=True)
        for note in notes:
            if "_status" not in note:
                continue
            end = note["_line"] + 1
            while end < len(lines) and not HEADING.match(lines[end]):
                end += 1
            body = [line for line in lines[note["_line"] + 1:end]
                    if not re.match(r"^(status|page):", line)]
            while body and not body[-1].strip():
                body.pop()
            fields = [f"page:     {note['_page']}".rstrip(),
                      f"status:   {note['_status']}"]
            tail = [""] if end < len(lines) else []
            lines[note["_line"] + 1:end] = body + fields + tail
        path.write_text("\n".join(lines), encoding="utf-8")


def write_facts_readme(research: Research) -> None:
    """Writes facts/README.md, whose first line is the contract version
    (check 12), when no one has: the version is code's to state, and no
    worker was told to write it (run human-touch, 2026-12-05)."""
    readme = research.facts_dir / PREP["facts_readme"]
    if research.facts_dir.is_dir() and not readme.exists():
        readme.write_text(f"{PREP['contract_version']}\n\nThe fact notes, one "
                          f"file per helper. Each note's quote is checked "
                          f"against its saved source by prepare.py.\n",
                          encoding="utf-8")


def table_rows(text: str) -> list:
    """Each Markdown table as (header cells, [row cells…])."""
    tables = []
    header = None
    for line in text.split("\n") + [""]:
        if not line.strip().startswith("|"):
            header = None
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if header is None:
            header = cells
            tables.append((header, []))
        elif not all(set(cell) <= set("-: ") for cell in cells):
            tables[-1][1].append(cells)
    return tables


def column(header: list, name: str):
    """The position of the column whose header starts with name, or None."""
    for number, cell in enumerate(header):
        if cell.lower().startswith(name.lower()):
            return number
    return None


def source_key(name: str) -> str:
    """A saved file's source: its name without folder, ending and the
    layout mark, so a PDF and both its texts are one source."""
    stem = pathlib.PurePath(name.strip("` ")).name
    stem = pathlib.PurePath(stem).stem
    return stem.removesuffix(PREP["layout_suffix"])


def index_files(research: Research) -> list:
    """The source index files: sources/README.md and each kind's."""
    return sorted(path for path in research.sources.rglob(PREP["index_name"]))


def index_rows(research: Research) -> list:
    """Every source row: (index file, header, cells)."""
    rows = []
    for path in index_files(research):
        for header, body in table_rows(path.read_text(encoding="utf-8")):
            if column(header, PREP["file_column"]) is None:
                continue
            rows.extend((path, header, cells) for cells in body)
    return rows


def check_files_and_index(research: Research) -> list:
    """Check 4: note files exist; every saved file has an index row; every
    row has its file or says it was not saved."""
    failures = []
    for note in research.notes:
        if research.text(note.get("file", "")) is None:
            failures.append(f"4 files: {where(note)}: no saved file "
                            f"{note.get('file')}")
    saved = {}
    skip = {PREP["index_name"], PREP["not_saved_name"]}
    for path in research.sources.rglob("*"):
        if path.is_file() and path.name not in skip:
            saved.setdefault(source_key(path.name), path)
    listed = set()
    for path, header, cells in index_rows(research):
        name = cells[column(header, PREP["file_column"])]
        key = source_key(name)
        listed.add(key)
        if key not in saved and PREP["not_saved_words"] not in " ".join(
                cells).lower():
            failures.append(f"4 files: {path.relative_to(research.topic)}: "
                            f"row {name} has no saved file")
    for key, path in sorted(saved.items()):
        if key not in listed:
            failures.append(f"4 files: {path.relative_to(research.topic)} "
                            f"has no index row")
    return failures


def report_sentences(text: str) -> list:
    """The report's checked sentences: prose split at full stops, and each
    table row, outside code blocks, headings, the top block and the
    sections settings name as not checked."""
    skipped = {name.lower() for name in PREP["sections_not_checked"]}
    sentences = []
    in_code = False
    in_skipped = False
    paragraph = []

    def end_paragraph():
        joined = " ".join(paragraph).strip()
        sentences.extend(part for part in re.split(r"(?<=[.!?])\s+(?=\S)",
                                                   joined) if part.strip())
        paragraph.clear()

    for line in text.split("\n"):
        if line.strip().startswith(FENCE):
            in_code = not in_code
            continue
        if in_code:
            continue
        if line.startswith("#"):
            end_paragraph()
            in_skipped = line.lstrip("#").strip().lower() in skipped
            continue
        if in_skipped or line.startswith(PREP["count_line_start"]):
            continue
        if re.match(r"^\*\*(Status|For|What|Why):?\*\*", line.strip()):
            continue
        if line.strip().startswith("|"):
            end_paragraph()
            if not set(line.replace("|", "").strip()) <= set("-: "):
                sentences.append(line.strip())
            continue
        if not line.strip():
            end_paragraph()
        else:
            paragraph.append(line.strip())
    end_paragraph()
    return sentences


def exempt_numbers(sentence: str, notes: list) -> str:
    """The sentence without the numbers that need no note: C- and
    Q-numbers, note ids, how-sure counts and the numbers in a cited
    source's file name."""
    text = CITE.sub(" ", sentence)
    text = C_NUMBER.sub(" ", text)
    text = Q_NUMBER.sub(" ", text)
    words = "|".join(re.escape(word) for word in PREP["sureness_words"])
    text = re.sub(rf"\b\d+\+?\s+(?:{words})\b", " ", text)
    for note in notes:
        for number in NUMBER.findall(pathlib.PurePath(
                note.get("file", "")).name):
            text = re.sub(rf"(?<![\d.,]){re.escape(number)}(?![\d]|[.,]\d)",
                          " ", text)
    return text


def check_report_cites(research: Research) -> list:
    """Check 5: every sentence with a number or a quote cites located,
    not withdrawn notes whose words hold its numbers and quotes."""
    if not research.report_file.is_file():
        return [f"5 cites: no report at {research.report_file.name}"]
    failures = []
    for sentence in report_sentences(research.report_file.read_text(
            encoding="utf-8")):
        ids = [each.strip() for group in CITE.findall(sentence)
               for each in group.split(",")]
        notes = [research.by_id[each] for each in ids
                 if each in research.by_id]
        short = sentence[:70]
        for each in ids:
            note = research.by_id.get(each)
            if note is None:
                failures.append(f"5 cites: '{short}': {each} does not exist")
            elif note.get("withdrawn"):
                failures.append(f"5 cites: '{short}': {each} is withdrawn")
            elif note.get("_status", note.get("status")) != PREP["located"]:
                failures.append(f"5 cites: '{short}': {each} is not located")
        quotes = [flat(a or b) for a, b in QUOTE.findall(sentence)]
        numbers = NUMBER.findall(exempt_numbers(sentence, notes))
        if (quotes or numbers) and not ids:
            failures.append(f"5 cites: '{short}': has a number or quote "
                            f"and cites no note")
            continue
        held = flat(" ".join(unquote(n.get("words", "")) for n in notes))
        bare = held.replace(",", "")
        for number in numbers:
            if not re.search(r"(?<!\d)(?<!\d\.)" + re.escape(
                    number.replace(",", "")) + r"(?!\d)(?!\.\d)", bare):
                failures.append(f"5 cites: '{short}': {number} is in no "
                                f"cited note's words")
        for quote in quotes:
            if quote not in held:
                failures.append(f"5 cites: '{short}': quote is in no cited "
                                f"note's words")
    return failures


def brief_questions(research: Research) -> list:
    """The brief's question names (Q0, Q1…) from its Questions table."""
    brief = research.notes_dir / PREP["brief"]
    if not brief.is_file():
        return []
    text = brief.read_text(encoding="utf-8")
    start = text.find("## " + PREP["questions_part"])
    if start < 0:
        return []
    part = text[start:].split("\n## ", 1)[0]
    return [cells[0] for _, body in table_rows(part) for cells in body
            if cells and Q_NUMBER.fullmatch(cells[0].strip())]


def check_no_evidence(research: Research) -> list:
    """Check 6: every question has a located note, or the report says
    no evidence was found for it."""
    report = (research.report_file.read_text(encoding="utf-8")
              if research.report_file.is_file() else "")
    failures = []
    for question in brief_questions(research):
        answered = any(
            question in re.split(r"[,\s]+", note.get("answers", ""))
            and note.get("_status", note.get("status")) == PREP["located"]
            and not note.get("withdrawn") for note in research.notes)
        said = any(re.search(r"\b" + re.escape(question) + r"\b", line)
                   and PREP["no_evidence"] in line.lower()
                   for line in report.split("\n"))
        if not answered and not said:
            failures.append(f"6 no evidence: {question} has no located note "
                            f"and the report does not say "
                            f"'{PREP['no_evidence']}'")
    return failures


def count_line(research: Research) -> str:
    """The counts only code writes."""
    live = [n for n in research.notes if not n.get("withdrawn")]
    located = sum(1 for n in live
                  if n.get("_status", n.get("status")) == PREP["located"])
    outside = sum(1 for n in live
                  if PREP["outside"] in n.get("answers", "").lower())
    sources = {source_key(cells[column(header, PREP["file_column"])])
               for _, header, cells in index_rows(research)}
    return (f"{PREP['count_line_start']} sources {len(sources)} · notes "
            f"{len(live)} · located {located} · not located "
            f"{len(live) - located} · outside the question {outside} · "
            f"withdrawn {len(research.notes) - len(live)}")


def check_counts_and_labels(research: Research) -> list:
    """Check 7: code rewrites its count lines; idea labels match the
    report; every idea line says how sure."""
    failures = []
    wanted = count_line(research)
    topic_readme = research.topic / PREP["topic_readme"]
    for path in (research.index_file, research.report_file, topic_readme):
        if not path.is_file():
            continue
        lines = path.read_text(encoding="utf-8").split("\n")
        changed = [wanted if line.startswith(PREP["count_line_start"])
                   else line for line in lines]
        if path == research.index_file and changed == lines and wanted not in lines:
            failures.append(f"7 counts: {path.name} has no line starting "
                            f"'{PREP['count_line_start']}'")
        if changed != lines:
            path.write_text("\n".join(changed), encoding="utf-8")
    if not research.index_file.is_file():
        return failures + [f"7 counts: no front door {PREP['front_door']}"]
    report = (research.report_file.read_text(encoding="utf-8")
              if research.report_file.is_file() else "")
    titles = {}
    for line in report.split("\n"):
        found = REPORT_IDEA.match(line.strip())
        if found:
            titles[found.group(1)] = flat(found.group(2)).rstrip(".").lower()
    for line in research.index_file.read_text(encoding="utf-8").split("\n"):
        found = IDEA_LINE.match(line.strip())
        if not found:
            continue
        parts = [part.strip() for part in found.group(2).split("·")]
        name = found.group(1)
        if len(parts) < 3 or not parts[1]:
            failures.append(f"7 labels: {name}: the idea line has no how-sure "
                            f"part")
        if name not in titles:
            failures.append(f"7 labels: {name} is in {PREP['front_door']} "
                            f"but not in the report")
        elif titles[name] != parts[0].rstrip(".").lower():
            failures.append(f"7 labels: {name}: the title differs from the "
                            f"report's")
    return failures


def check_extras(research: Research) -> list:
    """Check 8: every note outside the question says why it is kept."""
    return [f"8 extras: {where(note)}: outside the question, no 'why kept'"
            for note in research.notes
            if PREP["outside"] in note.get("answers", "").lower()
            and not note.get("why kept", "").strip()]


def check_ids(research: Research) -> list:
    """Check 9: ids are unique and in the <helper>-<digits> shape, the
    helper being the facts file's name."""
    failures = []
    seen = set()
    for note in research.notes:
        shape = rf"{re.escape(note['_helper'])}-\d{{{PREP['id_digits']}}}"
        if not re.fullmatch(shape, note["id"]):
            failures.append(f"9 ids: {where(note)}: not in the shape "
                            f"{note['_helper']}-" + "0" * PREP["id_digits"])
        if note["id"] in seen:
            failures.append(f"9 ids: {where(note)}: used twice")
        seen.add(note["id"])
    return failures


def check_nothing_dropped(research: Research) -> list:
    """Check 10: every source a ledger calls useful has a note."""
    noted = {source_key(note.get("file", "")) for note in research.notes}
    failures = []
    ending = PREP["ledger_ending"]
    for ledger in sorted(research.notes_dir.glob("*" + ending)):
        for header, body in table_rows(ledger.read_text(encoding="utf-8")):
            file_at = column(header, PREP["file_column"])
            verdict_at = column(header, PREP["verdict_column"])
            if file_at is None or verdict_at is None:
                continue
            for cells in body:
                if len(cells) <= max(file_at, verdict_at):
                    continue
                verdict = cells[verdict_at].strip().lower()
                if not verdict.startswith(PREP["useful_verdict"]):
                    continue
                for name in re.findall(r"[\w./-]+\.\w+", cells[file_at]):
                    # "(+ .layout.txt)" names no source of its own.
                    if source_key(name) and source_key(name) not in noted:
                        failures.append(f"10 dropped: {ledger.name}: {name} "
                                        f"is useful but has no note")
    return failures


def check_how_sure(research: Research) -> list:
    """Check 11: every C-number in the report is in "How far to trust
    this"."""
    if not research.report_file.is_file():
        return []
    text = research.report_file.read_text(encoding="utf-8")
    marker = "## " + PREP["trust_section"]
    start = text.find(marker)
    trust = text[start:].split("\n## ", 1)[0] if start >= 0 else ""
    named = set(C_NUMBER.findall(trust))
    rest = text[:start] + text[start:].split("\n## ", 1)[-1] \
        if start >= 0 and "\n## " in text[start:] else (
            text[:start] if start >= 0 else text)
    ideas = list(dict.fromkeys(C_NUMBER.findall(rest)))
    return [f"11 how sure: {idea} has no row in '{PREP['trust_section']}'"
            for idea in ideas if idea not in named]


def check_contract(research: Research) -> list:
    """Check 12: the version line, the README's start line, a licence in
    every source row, and every note's words still at its lines."""
    failures = []
    readme = research.facts_dir / PREP["facts_readme"]
    first = (readme.read_text(encoding="utf-8").split("\n")[0].strip()
             if readme.is_file() else "")
    if first != PREP["contract_version"]:
        failures.append(f"12 contract: facts/{PREP['facts_readme']} line 1 "
                        f"is not '{PREP['contract_version']}'")
    start = PREP["start_line"].format(report=research.report)
    topic_readme = research.topic / PREP["topic_readme"]
    top = []
    if topic_readme.is_file():
        for line in topic_readme.read_text(encoding="utf-8").split("\n"):
            if not line.startswith(start.split(":")[0] + ":"):
                break
            top.append(line.strip())
    if start not in top:
        failures.append(f"12 contract: the topic README does not open with "
                        f"'{start}'")
    for path, header, cells in index_rows(research):
        at = column(header, PREP["licence_column"])
        name = cells[column(header, PREP["file_column"])]
        if at is None or at >= len(cells) or not cells[at].strip(" -"):
            failures.append(f"12 contract: {path.relative_to(research.topic)}"
                            f": {name} has no {PREP['licence_column']}")
    failures.extend(f"12 contract: {where(note)}: words no longer at its "
                    f"lines" for note in research.notes
                    if check_words(research, note))
    return failures


CHECKS = {
    4: check_files_and_index, 5: check_report_cites, 6: check_no_evidence,
    7: check_counts_and_labels, 8: check_extras, 9: check_ids,
    10: check_nothing_dropped, 11: check_how_sure, 12: check_contract,
}


def run(research: Research, which: tuple) -> list:
    """Runs the chosen checks; writes the fields and lines code owns."""
    failures = []
    for note in research.notes:
        failures.extend(note_checks(research, note))
    failures = [f for f in failures if int(f.split()[0]) in which]
    write_code_fields(research)
    write_facts_readme(research)
    for number in sorted(set(which) - set(NOTE_CHECKS)):
        failures.extend(CHECKS[number](research))
    return failures


def summary(research: Research, which: tuple, failures: list) -> str:
    """The one line for "How far to trust this"."""
    failed = {int(f.split()[0]) for f in failures}
    passed = len([n for n in which if n not in failed])
    live = [n for n in research.notes if not n.get("withdrawn")]
    lost = sum(1 for n in live if n.get("_status") != PREP["located"])
    return (f"Checks: {passed} of {len(which)} passed · notes {len(live)} · "
            f"not located {lost} · {datetime.date.today().isoformat()}")


def report_only(research: Research, notes: list) -> list:
    """Checks 1-3 on these notes, one line per note; writes nothing."""
    lines = []
    for note in notes:
        failures = note_checks(research, note)
        lines.extend(failures or [f"{note['id']}: {note['_status']}"])
    lost = sum(1 for note in notes if note["_status"] != PREP["located"])
    lines.append(f"{len(notes)} notes, {lost} not located")
    return lines


def report_failed(lines: list, notes: list) -> bool:
    """Whether a report_only run found any failure."""
    return any(not line.endswith(f": {PREP['located']}")
               for line in lines[:-1]) or len(lines) != len(notes) + 1


def main(arguments: list) -> int:
    """Runs a command; gives the exit code."""
    if len(arguments) < 3 or arguments[0] not in ("check", "note", "source"):
        print(__doc__)
        return 2
    topic = pathlib.Path(settings.load()["research_root"]).expanduser() / arguments[1]
    if not topic.is_dir():
        print(f"no topic folder {topic}")
        return 2
    research = Research(topic, arguments[2])
    if arguments[0] == "check":
        which = ROUND_CHECKS if "--round" in arguments else tuple(range(1, 13))
        failures = run(research, which)
        print("\n".join(failures + [summary(research, which, failures)]))
        return 1 if failures else 0
    if arguments[0] == "source":
        if len(arguments) != 4:
            print("give one saved file")
            return 2
        key = source_key(arguments[3])
        notes = [note for note in research.notes
                 if source_key(note.get("file", "")) == key]
        if not notes:
            print(f"no notes from {arguments[3]}")
            return 2
    else:
        unknown = [each for each in arguments[3:] if each not in research.by_id]
        if unknown or len(arguments) < 4:
            print(f"no note {unknown or '(none given)'}")
            return 2
        notes = [research.by_id[each] for each in arguments[3:]]
    lines = report_only(research, notes)
    print("\n".join(lines))
    return 1 if report_failed(lines, notes) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
