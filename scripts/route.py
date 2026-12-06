"""Reads each source in a brief's Access by the cheapest way that works, and remembers it (design automations.md, 4c).

The person names a source, not a tool. Way auto tries, in order, and stops at the first that gives real text:
  1 web      a plain read (Scrapling, as save.py reads a page)            free
  2 obscura  Obscura, only if the person installed it                     free
  3 neo      BrowserOS neo, read only, only in a run that may use it (a brief with a neo row); code reads the page
             in neo (neo_read.py), checking the signed-in account once per site                    free
  4 apify    one named Apify actor, only with the key file and budget left (apify.py)      the person's credit
After a step reads a page, its text must hold real text (page_text.py: at least automations.min_real_chars once
links, images and data: URIs are dropped); an empty read counts as failed and the next step is tried, so a footer-only
or image-only page is never taken, nor remembered. A site in automations.sites (site_ways.py) has its own plain read (a
YouTube channel's feed, a YouTube search listed by yt-dlp, a subreddit's feed) and may set its own steps. A Query row
with no Link whose Source starts with a word in automations.query_links (such as "YouTube:") is read as that link.
A pinned Way (web, obscura, neo or apify) tries that step alone. A site that shows its content only to a signed-in
person (automations.login_hosts) skips the two free reads: they give a sign-in page that can pass for real text. Any other row with a Query and no Link is a plain
topic: the run searches it with WebSearch, no step reads it.

routes.json (in the automation's folder) keeps each source's working step, so the next run starts there; once every
automations.route_retry_days it tries the cheaper steps again. A source no step reads is skipped, and why goes to the
briefing's Skipped line.

What is in this file:
- order: the steps to try for one row, today.
- read_all: reads every Access row into <run folder>/sources/, writes sources.md (what the run reads) and
  route-skipped.json (what finish puts in Skipped), and updates routes.json.
- check_all: the same steps for automate.py check, into a scratch folder, never running a paid actor.
"""

import datetime
import json
import pathlib
import re
import tempfile
import urllib.parse

import apify
import browser_page
import neo
import neo_read
import page_text
import save
import settings
import site_ways
import speech
import store

STEPS = ("web", "obscura", "neo", "apify")
LABELS = {"web": "plain read", "obscura": "Obscura", "neo": "neo", "apify": "Apify"}
ROUTES = "routes.json"
SOURCES = "sources.md"
SKIPPED = "route-skipped.json"


def _key(row: dict) -> str:
    return row.get("link") or row.get("source", "")


def remembered(name: str) -> dict:
    """routes.json: {source link: {"route", "worked", "cheaper_tried"}}; {} when there is none or it is unreadable."""
    try:
        found = json.loads((store.folder(name) / ROUTES).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def _save_routes(name: str, routes: dict) -> None:
    path = store.folder(name) / ROUTES
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".json.part")
    part.write_text(json.dumps(routes, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    part.replace(path)


def order(row: dict, known: dict, today: datetime.date, retry_days: int) -> list:
    """The steps to try for one row today: a pinned Way alone; else from the remembered step, or from step 1 when
    nothing is remembered or the cheaper steps were last tried retry_days or more ago."""
    way = row.get("way") or "auto"
    if way != "auto":
        return [way]
    site = site_ways.entry(row.get("link", ""))
    steps = [step for step in (site or {}).get("steps") or STEPS if step in STEPS]
    route = (known or {}).get("route")
    try:
        tried = datetime.date.fromisoformat((known or {}).get("cheaper_tried", ""))
    except ValueError:
        tried = None
    if route not in steps or tried is None or (today - tried).days >= retry_days:
        return steps
    # Start at the step that worked; if it fails, the rest in the usual order.
    return [route] + [step for step in steps if step != route]


def is_video(link: str) -> bool:
    """A single video (speech.video_sites): its plain read is its captions, else its speech, never its page."""
    parts = urllib.parse.urlsplit(link)
    site = (parts.hostname or "").removeprefix("www.").removeprefix("m.") + parts.path.lower()
    return any(site.startswith(prefix) for prefix in settings.load()["speech"]["video_sites"])


def _plain(link: str, target: pathlib.Path, paid: bool = True, source: str = "") -> str:
    """Step 1: why a plain read gave no real text, or "" when target holds it. A site in automations.sites is read its
    own cheap way (site_ways.py). A video's plain read is its captions,
    else its speech transcribed on this computer, counted against the run's minutes (a ledger in the run folder;
    a check, which has no run folder, keeps no ledger)."""
    problem = save.address_problem(link, [])
    if problem:
        return problem
    site = site_ways.entry(link)
    if site:
        try:
            return site_ways.read(site, link, source or link, target)
        except Exception as error:  # noqa: BLE001 - one source must not stop the others
            return f"the read failed ({error.__class__.__name__})"
    if is_video(link):
        save.NOTE = ""
        try:
            ok = save.fetch_video(link, target, target.parent.parent / speech.LEDGER if paid else None)
        except Exception as error:  # noqa: BLE001 - one video must not stop the other sources
            return f"the read failed ({error.__class__.__name__})"
        return save.is_real(target.read_text(encoding="utf-8", errors="replace")) if ok else (
            save.NOTE or "no captions could be read")
    try:
        ok = save.fetch_web(link, target)
    except Exception as error:  # noqa: BLE001 - a timeout or a missing reader must not stop the other sources
        return f"the read failed ({error.__class__.__name__})"
    text = target.read_text(encoding="utf-8", errors="replace") if ok and target.is_file() else ""
    return save.is_real(text) if ok else "the read failed"


def _obscura(link: str, target: pathlib.Path) -> str:
    """Step 2: "" when Obscura read real text into target; else why (not installed counts as a why)."""
    if browser_page.program() is None:
        return "not installed (optional: /search-once:setup)"
    if save.address_problem(link, []):
        return save.address_problem(link, [])
    if not browser_page.fetch(link, target):
        return "could not open it"
    return save.is_real(target.read_text(encoding="utf-8", errors="replace"))


def try_step(step: str, row: dict, target: pathlib.Path, may_neo: bool, who: str, paid: bool,
             reader: neo_read.Reader = None) -> str:
    """One step for one row: "" when target now holds its text (or, unpaid, the step is ready), else why it did not
    work."""
    link = row.get("link", "")
    if step in ("web", "obscura", "neo") and not link:
        return "no link to open"
    if step in ("web", "obscura") and signed_in_only(link):
        # Its free read gives only a sign-in page, which can pass for real text (linkedin.com did, 2026-12-06).
        return "this site shows its content only to a signed-in person"
    if step == "web":
        return _plain(link, target, paid, row.get("source", ""))
    if step == "obscura":
        return _obscura(link, target)
    if step == "neo":
        if "neo" not in settings.load()["automations"]["ways_now"]:
            return "a later version"
        if not may_neo:
            return "not used by this automation (no neo row in Access)"
        why = neo.why_not()
        if why or not paid:
            return why
        return (reader or neo_read.Reader()).read(link, target)
    text, why = apify.read(row, who, paid)
    if why or not paid:
        return why
    target.write_text(text, encoding="utf-8", newline="\n")
    return ""


def signed_in_only(link: str) -> bool:
    """True for a site in automations.login_hosts (or a part of one, such as www.linkedin.com)."""
    host = (urllib.parse.urlsplit(link).hostname or "").removeprefix("www.").removeprefix("m.")
    return any(host == known or host.endswith("." + known) for known in settings.load()["automations"]["login_hosts"])


def _slug(number: int, row: dict) -> str:
    words = re.sub(r"[^a-z0-9]+", "-", (row.get("source") or "source").lower()).strip("-")[:40] or "source"
    return f"{number:02d}-{words}.md"


def read_rows(name: str, brief: dict, folder: pathlib.Path, today: datetime.date, paid: bool = True,
              reader: neo_read.Reader = None) -> list:
    """Each Access row by its steps; gives one result per row: {"row", "route", "file", "why"}.

    route is the step that worked, "search" for a plain topic, or "" when skipped (then why says, step by step, what
    each tried gave). A step that read an empty page has failed. routes.json is updated from what worked."""
    values = settings.load()["automations"]
    may_neo = any(r.get("way") == "neo" for r in brief["access"])
    routes = remembered(name)
    results = []
    reader = reader or neo_read.Reader()
    folder.mkdir(parents=True, exist_ok=True)
    for number, row in enumerate(brief["access"], start=1):
        if site_ways.query_link(row):
            row = dict(row, link=site_ways.query_link(row))
        if not row.get("link") and row.get("query"):
            results.append({"row": row, "route": "search", "file": "", "why": ""})
            continue
        known = routes.get(_key(row), {})
        steps = order(row, known, today, int(values["route_retry_days"]))
        target, tried, route = folder / _slug(number, row), [], ""
        for step in steps:
            why = try_step(step, row, target, may_neo, name, paid, reader)
            if not why and paid and not (step == "web" and site_ways.entry(row.get("link", ""))):
                # A site's own way (a feed, a listing) gave items or said why not; a page read must hold real text.
                why = page_text.why_empty(target.read_text(encoding="utf-8", errors="replace")
                                          if target.is_file() else "")
            if not why:
                route = step
                break
            target.unlink(missing_ok=True)
            tried.append(f"{LABELS[step]}: {why}")
        results.append({"row": row, "route": route, "file": target.as_posix() if route and paid and target.is_file()
                        else "", "why": "; ".join(tried) if not route else ""})
        # Only a step code saw work is remembered (never one only checked, as in automate.py check).
        if paid and route in STEPS:
            if (row.get("way") or "auto") == "auto":
                entry = dict(known, route=route, worked=today.isoformat())
                if steps[0] == STEPS[0]:  # this read began at step 1: the cheaper steps were tried today
                    entry["cheaper_tried"] = today.isoformat()
                routes[_key(row)] = entry
    _save_routes(name, routes)
    return results


def trim(path: pathlib.Path, limit: int) -> bool:
    """Cuts a saved page to its first `limit` characters (at a line end), saying so at the end; True when cut.
    Pages list the newest first, so the head is the part a briefing needs."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return False
    if limit <= 0 or len(text) <= limit:
        return False
    cut = text[:limit]
    cut = cut[:cut.rfind("\n")] if "\n" in cut else cut
    path.write_text(f"{cut}\n\n[cut here: the page has {len(text) - len(cut)} more characters, the oldest]\n",
                    encoding="utf-8", newline="\n")
    return True


def read_all(name: str, run_folder: pathlib.Path, brief: dict, today: datetime.date = None) -> list:
    """Reads every source for a run: files in <run>/sources/, the list in sources.md, the skipped in
    route-skipped.json. Gives the results (read_rows)."""
    today = today or datetime.date.today()
    reader = neo_read.Reader()
    results = read_rows(name, brief, run_folder / "sources", today, reader=reader)
    limit = settings.load()["automations"]["source_chars"]
    for one in results:  # a page is cut to its first source_chars, so no one page uses the run's whole budget
        if one.get("file") and one["route"] != "search":
            trim(pathlib.Path(one["file"]), limit)
    lines = ["# Sources, read by code before the run", ""]
    lines += [f"BrowserOS neo signed in as {who or 'no account that could be told'} on {site}"
              for site, who in reader.accounts.items()] + ([""] if reader.accounts else [])
    skipped = []
    for one in results:
        row = one["row"]
        if one["route"] == "search":
            lines.append(f"- {row['source']}: a topic to search with WebSearch: {row['query']}")
        elif one["route"]:
            lines.append(f"- {row['source']} ({one['route']}): {one['file']}")
        else:
            lines.append(f"- {row['source']}: skipped ({one['why']})")
            skipped.append(f"{row['source']} (no way could read it: {one['why']})")
    (run_folder / SOURCES).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    (run_folder / SKIPPED).write_text(json.dumps(skipped, indent=1, ensure_ascii=False) + "\n", encoding="utf-8",
                                      newline="\n")
    return results


def skipped(run_folder: pathlib.Path) -> list:
    """What read_all skipped, for the briefing's Skipped line ([] when the run has no such file)."""
    try:
        found = json.loads((run_folder / SKIPPED).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [str(item) for item in found] if isinstance(found, list) else []


def check_all(name: str, brief: dict, today: datetime.date = None) -> list:
    """The steps for automate.py check, in a scratch folder; Apify is checked (key, budget), never run."""
    with tempfile.TemporaryDirectory() as scratch:
        return read_rows(name, brief, pathlib.Path(scratch), today or datetime.date.today(), paid=False)
