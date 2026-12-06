"""The cheap plain read for sites whose page holds nothing without its own code (design automations.md, 4c).

Some pages read empty by a plain read but have a cheap, reliable text form: a YouTube channel has an RSS feed of its
latest uploads, a YouTube search can be listed by yt-dlp (the plugin's own), a subreddit has an RSS feed. Which link
gets which form is a table in the settings (automations.sites), never a site name in code; route.py's plain read uses
it when a row's link matches, and the steps a site tries can be set there too.

Each entry: "match" (host and path start, without www.; or a list of them), "way" ("feed" or "list"), and for a feed its address:
"feed" with {scheme}, {host}, {path} (no trailing /), {qs} ("?" and the link's query, or "") and {id}; {id} comes from
the link ("id_in_link", a pattern) or from the page ("id_in_page", a pattern on the page's HTML). "steps": the route
steps this site tries, in order (optional). automations.query_links turns a Query row with no Link into a link when
its Source starts with a known word ("YouTube: ...").

What is in this file:
- entry: the settings entry for a link, or None.
- query_link: the link a Query row stands for, or "".
- feed_text: an RSS or Atom feed as Markdown items (title, date, link; a podcast episode's sound as "audio:" and its
  length as "length:", from its enclosure and itunes:duration).
- read: the site's cheap read into a file: "" or why not.
"""

import pathlib
import re
import subprocess
import tempfile
import urllib.parse
import xml.etree.ElementTree as ElementTree

import save
import settings
import speech


def _values() -> dict:
    return settings.load()["automations"]


def _site(link: str) -> str:
    parts = urllib.parse.urlsplit(link or "")
    return (parts.hostname or "").removeprefix("www.").removeprefix("m.") + parts.path


def entry(link: str) -> dict:
    """The automations.sites entry whose match starts this link's host and path, or None."""
    site = _site(link).lower()
    for one in _values()["sites"]:
        matches = one["match"] if isinstance(one["match"], list) else [one["match"]]
        if any(site.startswith(match.lower()) for match in matches):
            return one
    return None


def query_link(row: dict) -> str:
    """For a Query row with no Link whose Source starts with a word in automations.query_links, that link."""
    word = re.split(r"[:\s]", (row.get("source") or "").strip().lower(), maxsplit=1)[0]
    template = _values()["query_links"].get(word)
    if row.get("link") or not row.get("query") or not template:
        return ""
    return template.replace("{query}", urllib.parse.quote_plus(row["query"]))


def _name(element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def feed_text(xml: str, source: str) -> str:
    """Each item of an RSS or Atom feed as "- title (date)" and its link; "" when there is none."""
    root = ElementTree.fromstring(xml)
    lines = []
    for item in (e for e in root.iter() if _name(e) in ("entry", "item")):
        fields = {_name(child): child for child in item}
        title = (fields.get("title").text or "").strip() if "title" in fields else ""
        link = fields.get("link")
        address = (link.get("href") or link.text or "").strip() if link is not None else ""
        date = next(((fields[k].text or "").strip() for k in ("published", "pubDate", "updated") if k in fields), "")
        sound = fields.get("enclosure")
        audio = (sound.get("url") or "").strip() if sound is not None and (sound.get("type") or "audio").startswith(
            "audio") else ""
        length = (fields["duration"].text or "").strip() if "duration" in fields else ""
        if title:
            lines.append(f"- {title}{f' ({date})' if date else ''}\n  {address}" + (f"\n  audio: {audio}" if audio else "")
                         + (f"\n  length: {length}" if audio and length else ""))
    return f"# {source} (its feed, newest first)\n\n" + "\n".join(lines) + "\n" if lines else ""


def _feed_link(one: dict, link: str) -> str:
    """The feed's address for this link; "" when its id cannot be found."""
    parts = urllib.parse.urlsplit(link)
    found = ""
    if one.get("id_in_link"):
        match = re.search(one["id_in_link"], link)
        found = match.group(1) if match else ""
    elif one.get("id_in_page"):
        with tempfile.TemporaryDirectory() as scratch:
            page = pathlib.Path(scratch) / "page.html"
            if save.fetch_curl(link, page):
                match = re.search(one["id_in_page"], page.read_text(encoding="utf-8", errors="replace"))
                found = match.group(1) if match else ""
    if "{id}" in one["feed"] and not found:
        return ""
    return one["feed"].format(scheme=parts.scheme, host=parts.netloc, path=parts.path.rstrip("/"),
                              qs=f"?{parts.query}" if parts.query else "", id=found)


def _list(link: str, source: str, target: pathlib.Path) -> str:
    """A listing page's videos by the plugin's own yt-dlp, without downloading: title, channel, link."""
    program = speech.own_tool("yt-dlp")
    if program is None:
        return "the plugin's own yt-dlp is missing (/search-once:setup installs it)"
    done = subprocess.run([str(program), "--no-update", "--flat-playlist", "--playlist-end",
                           str(int(_values()["list_items"])), "--print", "%(title)s\t%(channel)s\t%(url)s", link],
                          capture_output=True, timeout=180)
    rows = [line.split("\t") for line in done.stdout.decode("utf-8", errors="replace").splitlines() if "\t" in line]
    if not rows:
        return f"yt-dlp listed nothing (exit {done.returncode})"
    lines = [f"- {title} ({channel})\n  {address}" for title, channel, address in (r[:3] for r in rows if len(r) >= 3)]
    target.write_text(f"# {source} (listed by yt-dlp)\n\n" + "\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return ""


def read(one: dict, link: str, source: str, target: pathlib.Path) -> str:
    """The site's cheap read of link into target: "" when it wrote items, else why not."""
    if one["way"] == "list":
        return _list(link, source, target)
    address = _feed_link(one, link)
    if not address:
        return "its feed address could not be found"
    with tempfile.TemporaryDirectory() as scratch:
        raw = pathlib.Path(scratch) / "feed.xml"
        if not save.fetch_curl(address, raw):
            return "its feed could not be fetched"
        try:
            text = feed_text(raw.read_text(encoding="utf-8", errors="replace"), source)
        except ElementTree.ParseError:
            return "its feed was not a feed (the site may be refusing plain reads)"
    if not text:
        return "its feed had no items"
    target.write_text(text, encoding="utf-8", newline="\n")
    return ""
