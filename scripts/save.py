"""Saves one source into a research topic, or reuses a saved copy (run.md, section 2).

Command (from any folder; <topic> is a folder under the research_root setting):
  "<python>" "<plugin>/scripts/save.py" <topic> <link> --kind <paper|web|video|github|book>
      [--name <file name>] [--title T] [--author A] [--who W] [--page-date D]
      [--log <run log>] [--no-person] [--from-file <saved file> --private]

In order: look for the link in every topic's source index and reuse a fresh copy (R6); check the address (R16); fetch
with the free tool for the kind; check the page is real (a web page that is not: open it in Obscura, the browser the
plugin installs, when the Browser setting is Obscura); write the index row with fingerprints, licence and Private.
Prints one line: "saved <file>", "reused <file>", or "blocked <why>". Exit 0 for saved or reused, 1 for blocked or
refused, 3 when the page needs the logged-in browser (Browser set to BrowserOS neo and a person is there; with
--no-person that browser is never used and the page is blocked like any other).

Only this script fetches. It never changes a saved file (R5); a stale source gets a new, dated copy.
"""

import argparse
import datetime
import hashlib
import ipaddress
import json
import pathlib
import re
import socket
import os
import subprocess
import sys
import tempfile
import urllib.parse

import browser_page
import pdf_text
import settings
import speech
from prepare import table_rows, column

KINDS = ("paper", "web", "video", "github", "book")
FOLDER = {"paper": "papers", "web": "web", "video": "videos", "github": "web", "book": "books"}
COLUMNS = ["File", "Title", "Author", "Kind", "Who", "Link", "Page date", "Saved", "Fingerprint", "Layout",
           "Layout fingerprint", "Licence", "Private", "Read", "Verdict"]
MAX_ADDRESS = 300
RUN_LOG = None  # the run log of the save in progress; every extra fetch is written to it
NOTE = ""  # why the last fetch failed, when the fetcher knows better than "the fetch failed" (speech.py's reasons)
CC_LINK = re.compile(r"https?://creativecommons\.org/(?:licenses|publicdomain)/[a-z0-9.\-/]+", re.I)


def root() -> pathlib.Path:
    """The folder that holds every research topic."""
    return pathlib.Path(settings.load()["research_root"]).expanduser()


def fingerprint(path: pathlib.Path) -> str:
    """SHA-256 of a saved file."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def clean_link(link: str) -> str:
    """The link without its fragment, so one page has one address."""
    return urllib.parse.urldefrag(link.strip())[0]


def all_rows(base: pathlib.Path) -> list:
    """Every source row in every topic under base: (index file, row as a dict)."""
    found = []
    for index in sorted(base.glob("*/sources/*/README.md")):
        for header, body in table_rows(index.read_text(encoding="utf-8")):
            if column(header, "File") is None or column(header, "Link") is None:
                continue
            for cells in body:
                found.append((index, dict(zip(header, cells + [""] * (len(header) - len(cells))))))
    return found


def is_stale(row: dict, kind: str, today: datetime.date) -> bool:
    """Whether a saved copy is too old for its kind (D3: web and github go stale after a day)."""
    days = settings.load()["stale_after_days"].get(kind)
    if days is None:
        return False
    try:
        saved = datetime.date.fromisoformat(row.get("Saved", "")[:10])
    except ValueError:
        return True
    return (today - saved).days >= days


def unsafe_path(part: str) -> bool:
    """Whether a topic or file name is absolute, empty or climbs out of its folder."""
    return not part or pathlib.PurePath(part).is_absolute() or ".." in pathlib.PurePath(part).parts \
        or "\\" in part


def public_host(link: str) -> bool:
    """False when the host is localhost or resolves to a private, loopback or link-local address (cloud metadata)."""
    host = urllib.parse.urlsplit(link).hostname or ""
    if not host or host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        return False
    try:
        found = {info[4][0].split("%")[0] for info in socket.getaddrinfo(host, None)}
    except OSError:
        return True  # does not resolve: the fetch will fail by itself
    return all(ipaddress.ip_address(address).is_global for address in found)


def address_problem(link: str, private_rows: list) -> str:
    """Why an address may not be fetched, or "" (R16; run.md section 2)."""
    parts = urllib.parse.urlsplit(link)
    if parts.scheme not in ("http", "https"):
        return "only http and https links are fetched"
    if parts.username or parts.password:
        return "a link with a login part is refused"
    if len(link) > MAX_ADDRESS:
        return f"the address is over {MAX_ADDRESS} characters"
    if not public_host(link):
        return "the address points to this machine or a private network"
    lowered = link.lower()
    for row in private_rows:
        for value in (row.get("Title", ""), row.get("Link", "")):
            if len(value) > 3 and value.lower() in lowered:
                return "the address holds a private source's title or link"
    return ""


def is_real(text: str) -> str:
    """Why a saved page is not the real page, or ""."""
    if len(text.strip()) < 200:
        return "the saved page is empty or too short"
    head = text[:3000].lower()
    for phrase in settings.load()["blocked_phrases"]:
        if phrase in head:
            return f"the page says '{phrase}'"
    return ""


def slug(link: str) -> str:
    """A file name from a link: host and path, lower case, at most 60 characters."""
    parts = urllib.parse.urlsplit(link)
    text = (parts.netloc.removeprefix("www.") + "-" + parts.path).lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:60].strip("-") or "source"


def tool(name: str) -> str:
    """A fetch tool installed with the plugin (beside this Python, in the plugin's venv); else the name, from PATH."""
    for beside in (pathlib.Path(sys.executable).parent / name, pathlib.Path(sys.executable).parent / f"{name}.exe"):
        if beside.is_file():  # the .exe is Windows
            return str(beside)
    return name


def run(command: list, out: pathlib.Path = None) -> bool:
    """Runs one fetch command (no shell); writes its output to out when given."""
    done = subprocess.run(command, capture_output=True, timeout=300)
    if out is not None and done.returncode == 0:
        out.write_bytes(done.stdout)
    return done.returncode == 0


def fetch_curl(link: str, out: pathlib.Path) -> bool:
    """curl that follows redirects, then throws the file away when it ended on a private address."""
    done = subprocess.run(["curl", "-sL", "--max-redirs", "5", "-w", "%{url_effective}", "-o", str(out), link],
                          capture_output=True, timeout=300)
    if done.returncode == 0 and not public_host(done.stdout.decode(errors="replace").strip()):
        out.unlink(missing_ok=True)
        return False
    return done.returncode == 0


def redirects_public(link: str) -> bool:
    """Follows redirects with curl (no body kept) and says whether the final address is public (R16)."""
    done = subprocess.run(["curl", "-sL", "--max-redirs", "5", "-o", os.devnull, "-w", "%{url_effective}", link],
                          capture_output=True, timeout=300)
    return public_host(done.stdout.decode(errors="replace").strip() or link)


def fetch_web(link: str, target: pathlib.Path) -> bool:
    """A web page as Markdown, with Scrapling: the article, then main, then the whole page."""
    if not redirects_public(link):
        return False
    for selector in (["-s", "article"], ["-s", "main"], []):
        if run([tool("scrapling"), "extract", "get", link, str(target)] + selector) and target.is_file() \
                and len(target.read_text(errors="replace").strip()) >= 200:
            return True
    return target.is_file()


def fetch_paper(link: str, target: pathlib.Path) -> bool:
    """A PDF, kept beside its two texts: plain (sentences) and layout (tables)."""
    pdf = target.with_suffix(".pdf")
    # An arXiv abstract page is HTML; its paper is the PDF at the same number (run human-touch, 2026-12-05).
    link = re.sub(r"^(https?://(?:www\.)?arxiv\.org)/abs/", r"\1/pdf/", link)
    if not fetch_curl(link, pdf):
        return False
    layout = target.with_name(target.stem + settings.load()["prepare"]["layout_suffix"] + ".txt")
    return pdf_text.write_texts(pdf, target, layout)


def fetch_github(link: str, target: pathlib.Path) -> bool:
    """A GitHub repository, issue or pull request as JSON, with Agent Reach."""
    return redirects_public(link) and run([tool("agent-reach"), "github", "read", link], target)


def vtt_text(vtt: str) -> str:
    """Captions as plain text: no header, timings, tags or repeated lines."""
    lines = []
    for line in vtt.splitlines():
        line = re.sub(r"<[^>]+>", "", line).strip()
        if not line or line.startswith(("WEBVTT", "Kind:", "Language:")) or "-->" in line or line.isdigit():
            continue
        if not lines or lines[-1] != line:
            lines.append(line)
    return " ".join(lines)


def speech_ledger(log: pathlib.Path = None) -> pathlib.Path:
    """The file counting a run's minutes of speech: beside its run log; None for a save with no run (the default
    fetch log), which has only the per-video bound."""
    log = log or RUN_LOG
    return log.parent / speech.LEDGER if log is not None and log.name != "fetch-log.md" else None


def fetch_video(link: str, target: pathlib.Path, ledger: pathlib.Path = None, speech_too: bool = True) -> bool:
    """A video's English captions as Markdown (title, link, text): Agent Reach, then the plugin's own yt-dlp when it
    is rate limited; with no captions, its sound transcribed on this computer (speech.py), when the person installed
    the speech model and speech_too (videos.py decides about speech itself). Never the system's yt-dlp."""
    global NOTE
    if not redirects_public(link):
        return False
    done = subprocess.run([tool("agent-reach"), "youtube", "subtitle", link, "--lang", "en,en-orig"], capture_output=True,
                          timeout=300)
    try:
        item = json.loads(done.stdout)["items"][0]
        target.write_text(f"# {item['title']}\n\nLink: {item['url']}\n\n{item['text']}\n", encoding="utf-8")
        return True
    except (ValueError, KeyError, IndexError, TypeError):
        pass
    if RUN_LOG is not None:
        log_fetch(RUN_LOG, link)
    yt = speech.own_tool("yt-dlp")
    if yt is None:
        NOTE = "no captions read: the plugin's own yt-dlp is missing (/search-once:setup installs it)"
        return False
    with tempfile.TemporaryDirectory() as scratch:
        subprocess.run([str(yt), "--skip-download", "--write-auto-subs", "--sub-langs", "en-orig,en",
                        "--sub-format", "vtt", "-o", str(pathlib.Path(scratch) / "%(id)s.%(ext)s"), link],
                       capture_output=True, timeout=300)
        captions = sorted(pathlib.Path(scratch).glob("*.vtt"))
        if not captions and not speech_too:
            NOTE = "no captions"
            return False
        if not captions:
            NOTE = speech.video_text(link, target, ledger if ledger is not None else speech_ledger())
            return not NOTE
        title = subprocess.run([str(yt), "--skip-download", "--print", "%(channel)s | %(title)s", link],
                               capture_output=True, timeout=120).stdout.decode(errors="replace").strip()
        text = vtt_text(captions[0].read_text(encoding="utf-8", errors="replace"))
        target.write_text(f"# {title}\n\nLink: {link}\n\n{text}\n", encoding="utf-8")
        return True


def fetch_book(link: str, target: pathlib.Path) -> bool:
    """A free book's text (public domain or openly lent), with curl."""
    return fetch_curl(link, target)


NOT_SAVED = settings.load()["prepare"]["not_saved_words"]
FETCHERS = {"web": fetch_web, "paper": fetch_paper, "github": fetch_github, "video": fetch_video, "book": fetch_book}
ENDINGS = {"web": ".md", "paper": ".txt", "github": ".json", "video": ".md", "book": ".txt"}


def arxiv_licence(link: str) -> str:
    """An arXiv paper's licence link, read from its abstract page, or ""."""
    found = re.search(r"arxiv\.org/(?:abs|pdf)/([0-9]+\.[0-9]+)", link)
    if not found:
        return ""
    abstract = f"https://arxiv.org/abs/{found.group(1)}"
    if RUN_LOG is not None:
        log_fetch(RUN_LOG, abstract)
    page = subprocess.run(["curl", "-sL", abstract], capture_output=True,
                          timeout=60).stdout.decode(errors="replace")
    licence = re.search(r'href="(https?://(?:creativecommons\.org|arxiv\.org/licenses)[^"]+)"', page)
    return licence.group(1) if licence else ""


def licence_of(kind: str, link: str, saved_text: str) -> str:
    """The licence read at save time: arXiv's abstract page, a Creative Commons link on the page, else unknown."""
    if kind == "paper":
        found = arxiv_licence(link)
        if found:
            return found
    found = CC_LINK.search(saved_text)
    return found.group(0) if found else "unknown"


def add_row(index: pathlib.Path, row: dict) -> None:
    """Appends one row to a kind's index, making the index with its header when new."""
    if not index.is_file():
        index.parent.mkdir(parents=True, exist_ok=True)
        index.write_text(f"# Sources: {index.parent.name}\n\n| " + " | ".join(COLUMNS) + " |\n|"
                         + "---|" * len(COLUMNS) + "\n", encoding="utf-8")
    cells = [str(row.get(name, "")).replace("|", "/").replace("\n", " ") for name in COLUMNS]
    with index.open("a", encoding="utf-8") as out:
        out.write("| " + " | ".join(cells) + " |\n")


def log_fetch(log: pathlib.Path, link: str) -> None:
    """Writes the fetched address to the run log (run.md, section 4)."""
    log.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().isoformat(timespec="seconds")
    with log.open("a", encoding="utf-8") as out:
        out.write(f"- fetched {stamp} {link}\n")


def save(topic: str, link: str, kind: str, name: str = "", meta: dict = None, log: pathlib.Path = None,
         person: bool = True, today: datetime.date = None) -> tuple:
    """Saves or reuses one source; gives (exit code, one line)."""
    meta = meta or {}
    today = today or datetime.date.today()
    base = root()
    if unsafe_path(topic) or (name and unsafe_path(name)) or (name and "/" in name):
        return 1, "blocked the topic and the name must stay inside the research folder (no '..', no absolute path)"
    if log is not None and not log.resolve().is_relative_to(base.resolve()):
        return 1, "blocked the run log must be a file inside the research folder"
    topic_dir = base / topic
    link = clean_link(link)
    rows = all_rows(base)
    private = [row for _, row in rows if row.get("Private", "").lower() == "yes"]
    index = topic_dir / "sources" / FOLDER[kind] / "README.md"
    same = [(where, row) for where, row in rows if clean_link(row.get("Link", "")) == link and row.get("File")]
    fresh = [(where, row) for where, row in same if not is_stale(row, kind, today)
             and not row.get("File", "").lower().startswith(("blocked:", NOT_SAVED + ":"))]
    if fresh:
        where, row = fresh[-1]
        if where.parent.parent.parent != topic_dir:
            reused = dict(row)
            # os.path.relpath (Path.relative_to(walk_up=True) needs 3.12; the tests also run on 3.9), written with "/"
            # on every system so an index row reads the same on Windows.
            reused["File"] = pathlib.PurePath(os.path.relpath(where.parent / row["File"], index.parent)).as_posix()
            if row.get("Layout"):
                reused["Layout"] = pathlib.PurePath(os.path.relpath(where.parent / row["Layout"],
                                                                    index.parent)).as_posix()
            add_row(index, reused)
        return 0, f"reused {where.parent / row['File']}"
    problem = address_problem(link, private)
    if problem:
        return 1, f"blocked {problem}"
    stem = name or slug(link)
    if same:
        stem = f"{stem}-{today.isoformat()}"
    target = index.parent / (stem + ENDINGS[kind])
    layout = target.with_name(target.stem + settings.load()["prepare"]["layout_suffix"] + ".txt")
    pdf = target.with_suffix(".pdf")
    taken = [path for path in ([target, pdf, layout] if kind == "paper" else [target]) if path.exists()]
    if taken:
        return 1, f"blocked {taken[0].name} already exists; saved files are never changed"
    target.parent.mkdir(parents=True, exist_ok=True)
    if log is None:
        log = base / "fetch-log.md"
    log_fetch(log, link)
    global RUN_LOG
    RUN_LOG = log
    row = {"File": target.name, "Kind": kind, "Link": link, "Saved": today.isoformat(), "Private": "no",
           "Title": meta.get("title", ""), "Author": meta.get("author", ""), "Who": meta.get("who", ""),
           "Page date": meta.get("page_date", "")}
    global NOTE
    NOTE = ""
    ok = FETCHERS[kind](link, target)
    text = target.read_text(encoding="utf-8", errors="replace") if target.is_file() else ""
    why = (NOTE or "the fetch failed") if not ok else is_real(text)
    browser = settings.load()["browser"]
    if ok and why and kind == "web" and browser == "obscura":
        # The usual saver loaded the page (a refused private redirect or a failed fetch never gets here: Obscura checks
        # no address) but got no real text: it may appear only after its own code runs. Open it in Obscura.
        target.unlink(missing_ok=True)
        if browser_page.fetch(link, target):
            text = target.read_text(encoding="utf-8", errors="replace")
            why = is_real(text)
    if why:
        for leftover in (target, pdf, layout):  # none of them existed before this run (checked above)
            if kind == "paper" or leftover == target:
                leftover.unlink(missing_ok=True)
        if browser == "neo" and kind == "web" and person:
            return 3, f"blocked {why}; open it in the logged-in browser"
        # Check 4 of prepare.py reads a row without a file as fine only when it says "not saved".
        row.update({"File": f"{NOT_SAVED}: {why}", "Licence": "unknown"})
        add_row(index, row)
        hint = ("" if kind != "web" else "; if it needs a login, BrowserOS neo can read it (set Browser to BrowserOS neo; "
                "/search-once:setup helps set it up)")
        missing = "" if kind != "web" or browser_page.program() or browser_page.no_build() \
            else "; Obscura, a browser that can read pages like this, is not installed (optional: /search-once:setup)"
        return 1, f"blocked {why}{missing}{hint}"
    row["Fingerprint"] = fingerprint(target)
    if kind == "paper" and layout.is_file():
        row["Layout"], row["Layout fingerprint"] = layout.name, fingerprint(layout)
    row["Licence"] = licence_of(kind, link, text)
    add_row(index, row)
    return 0, f"saved {target}"


def register(topic: str, link: str, kind: str, saved: pathlib.Path, meta: dict = None, private: bool = False,
             today: datetime.date = None) -> tuple:
    """Adds the index row for a file already saved by another tool (the logged-in browser's neo_save.py).

    The file must already sit in the topic's kind folder; a page read through a login is marked Private (D4).
    """
    meta = meta or {}
    today = today or datetime.date.today()
    index = root() / topic / "sources" / FOLDER[kind] / "README.md"
    if not saved.is_file() or saved.resolve().parent != index.parent.resolve():
        return 1, f"blocked {saved} is not a saved file in {index.parent}"
    why = is_real(saved.read_text(encoding="utf-8", errors="replace"))
    if why:
        return 1, f"blocked {why}"
    add_row(index, {"File": saved.name, "Kind": kind, "Link": clean_link(link), "Saved": today.isoformat(),
                    "Fingerprint": fingerprint(saved), "Licence": licence_of("web", link, saved.read_text(
                        encoding="utf-8", errors="replace")) if kind != "paper" else "unknown",
                    "Private": "yes" if private else "no", "Title": meta.get("title", ""),
                    "Author": meta.get("author", ""), "Who": meta.get("who", ""),
                    "Page date": meta.get("page_date", "")})
    return 0, f"saved {saved}"


def main(arguments: list) -> int:
    """Runs the command; gives the exit code."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("topic")
    parser.add_argument("link")
    parser.add_argument("--kind", choices=KINDS, required=True)
    parser.add_argument("--name", default="")
    for field in ("title", "author", "who", "page-date"):
        parser.add_argument("--" + field, default="")
    parser.add_argument("--log", default=None)
    parser.add_argument("--no-person", action="store_true")
    parser.add_argument("--from-file", default="")
    parser.add_argument("--private", action="store_true")
    given = parser.parse_args(arguments)
    meta = {"title": given.title, "author": given.author, "who": given.who, "page_date": given.page_date}
    if given.from_file:
        code, line = register(given.topic, given.link, given.kind, pathlib.Path(given.from_file), meta, given.private)
    else:
        code, line = save(given.topic, given.link, given.kind, given.name, meta,
                          pathlib.Path(given.log) if given.log else None, not given.no_person)
    print(line)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
