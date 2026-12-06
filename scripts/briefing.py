"""Writes a personal briefing and what it leaves behind (design automations.md, "Data storage" and "The contract").

What is in this file:
- with_today: the brief with today.json's one-day weights or count laid over it (ignored after its date).
- seen_links / add_seen: seen.json, the links already sent; a link in it is never sent again.
- write: the briefing file <research_root>/<topic>/quick/<YYYY-MM-DD-HHMM>-<name>.md, in the contract's shape.
- add_readme_line: one line for it at the top of the topic's README under "## Quick", newest first.
- copy_run: a copy of a real run (the briefing, sources.md and the saved sources with the videos' transcripts and
  summaries) in the person's Copy to folder: <folder>/<automation>/<YYYY-MM-DD-HHMM>/; "" or why not.

Code, not the model, writes all of these, so their shape holds (bank page "Hyrum's Law": only added to).
seen.json keeps the old AI digest's shape: {"seen": [{"url": ..., "date": ...}]}.
"""

import datetime
import json
import pathlib
import shutil

import rank

QUICK = "## Quick"


def with_today(brief: dict, folder: pathlib.Path, day: datetime.date) -> dict:
    """The brief, with today.json's weights ({criterion: weight}) and count laid over it when its date is today."""
    try:
        today = json.loads((folder / "today.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return brief
    if not isinstance(today, dict) or today.get("date") != day.isoformat():
        return brief
    changed = dict(brief)
    weights = {str(k).strip().lower(): v for k, v in (today.get("weights") or {}).items()}
    changed["criteria"] = [dict(c, weight=float(weights.get(c["name"].strip().lower(), c["weight"])))
                           for c in brief["criteria"]]
    if isinstance(today.get("count"), int) and today["count"] > 0:
        changed["count"] = today["count"]
    return changed


def seen_links(folder: pathlib.Path) -> set:
    """The links already sent, as rank.link_key forms; an unreadable seen.json raises, never counts as empty."""
    path = folder / "seen.json"
    if not path.exists():
        return set()
    data = json.loads(path.read_text(encoding="utf-8"))
    return {rank.link_key(entry["url"]) for entry in data.get("seen", []) if entry.get("url")}


def add_seen(folder: pathlib.Path, links: list, day: datetime.date) -> None:
    """Adds the links sent today to seen.json (written whole, then moved into place)."""
    path = folder / "seen.json"
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"seen": []}
    data.setdefault("seen", []).extend({"url": link, "date": day.isoformat()} for link in links)
    part = path.with_suffix(".json.part")
    part.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    part.replace(path)


def _one_line(text) -> str:
    return " ".join(str(text or "").split())


def text(name: str, ranked: dict, now: datetime.datetime, tokens: int, ceiling: int, skipped: list,
         minimum: float) -> str:
    """The briefing in the contract's shape."""
    lines = [f"# {name} · {now.strftime('%Y-%m-%d %H:%M')}", ""]
    for item in ranked["picks"]:
        why_listed = "On your always-list, listed whatever its score. " if item.get("always_listed") else ""
        lines.append(f"- {_one_line(item.get('line'))} ({item['link']}) · {item['score']:g}/10 · "
                     f"{why_listed}{_one_line(item.get('reason'))}")
        if item.get("summary"):  # a video's or podcast episode's summary from its transcript (videos.py)
            lines.append(f"  Summary: {_one_line(item['summary'])}")
    if not ranked["picks"]:
        lines.append(f"Nothing at or above the minimum score ({minimum:g}) this time; nothing sent.")
    lines += ["", "## Also seen", ""]
    lines += [f"- {_one_line(item.get('line'))} ({item['link']})" for item in ranked["also"]] or ["- none"]
    why = [_one_line(s) for s in skipped if _one_line(s)]
    if ranked["sent_before"]:
        why.append(f"{ranked['sent_before']} sent before")
    if ranked["never"]:
        why.append(f"{ranked['never']} under Never")
    lines += ["", f"Tokens: {tokens} of {ceiling}", f"Skipped: {'; '.join(why) or 'nothing'}", ""]
    return "\n".join(lines)


def write(root: pathlib.Path, topic: str, name: str, body: str, now: datetime.datetime) -> pathlib.Path:
    """Writes the briefing file and its README line; gives the file's path. A file of that minute is never
    overwritten: a second one gets -2, -3."""
    quick = root / topic / "quick"
    quick.mkdir(parents=True, exist_ok=True)
    stem = f"{now.strftime('%Y-%m-%d-%H%M')}-{name}"
    path, number = quick / f"{stem}.md", 2
    while path.exists():
        path, number = quick / f"{stem}-{number}.md", number + 1
    path.write_text(body, encoding="utf-8", newline="\n")
    return path


def add_readme_line(root: pathlib.Path, topic: str, path: pathlib.Path, label: str) -> None:
    """Puts "- [label](quick/<file>)" at the top of the topic README's "## Quick" part (made when missing)."""
    readme = root / topic / "README.md"
    entry = f"- [{label}](quick/{path.name})"
    lines = readme.read_text(encoding="utf-8").splitlines() if readme.exists() else [f"# {topic}"]
    if QUICK in lines:
        at = lines.index(QUICK) + 1
        while at < len(lines) and not lines[at].strip():
            at += 1
        lines[at:at] = [entry]
        if lines[at - 1].strip():
            lines.insert(at, "")
    else:
        lines += ["", QUICK, "", entry]
    readme.write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8", newline="\n")


def copy_run(folder: str, name: str, briefing_path: pathlib.Path, run_folder: pathlib.Path,
             now: datetime.datetime) -> str:
    """Copies the briefing, sources.md and sources/ to <folder>/<name>/<YYYY-MM-DD-HHMM>/ (-2, -3 when taken); gives
    "" or why not, for the Skipped line. Never inside the plugin's folder (automation_brief.copy_problem)."""
    import automation_brief  # here: only a run with a Copy to part needs it
    problem = automation_brief.copy_problem(folder)
    if problem:
        return problem.replace("Copy to: ", "not copied: ", 1)
    stem = pathlib.Path(folder).expanduser() / name / now.strftime("%Y-%m-%d-%H%M")
    target, number = stem, 2
    try:
        while target.exists():
            target, number = stem.with_name(f"{stem.name}-{number}"), number + 1
        target.mkdir(parents=True)
        shutil.copy2(briefing_path, target / briefing_path.name)
        if (run_folder / "sources.md").is_file():
            shutil.copy2(run_folder / "sources.md", target / "sources.md")
        if (run_folder / "sources").is_dir():
            shutil.copytree(run_folder / "sources", target / "sources")
    except OSError as error:
        return f"not copied to {folder} ({error.__class__.__name__}: {error.strerror or error})"
    return ""
