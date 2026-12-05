"""Turns a page that BrowserOS neo wrote to a file into a clean saved source.

A BrowserOS neo `run` whose result is larger than `maxChars` writes the
result to a local file instead of returning it, so the page text never passes
through the model. This script reads that file, takes out the page text, drops
the untrusted-content markers and runs of spaces, and writes the source file
with its link and the day it was read on top.

Usage:
    python3 neo_save.py <browseros-output-file> <saved-source-file> <page-link>
"""

import datetime
import json
import re
import sys

_MARKER = re.compile(r"^\[(END_)?UNTRUSTED_PAGE_CONTENT[^\]]*\][^\n]*\n?", re.M)
_SPACES = re.compile(r"[ \t]{2,}")


def page_text(raw: str) -> str:
    """Returns the clean page text from a BrowserOS neo output file.

    Two shapes are read: the older text file ("… return: <JSON string>") and
    the newer JSON file, whose page text is in structuredContent.value.
    """
    if raw.lstrip().startswith("{"):
        text = json.loads(raw)["structuredContent"]["value"]
    else:
        text = json.loads(raw.split("return: ", 1)[1])
    text = _MARKER.sub("", text)
    return _SPACES.sub(" ", text)


def main(argv: list[str]) -> None:
    source_file, saved_file, link = argv[1:4]
    with open(source_file, encoding="utf-8") as f:
        text = page_text(f.read())
    today = datetime.date.today().isoformat()
    with open(saved_file, "w", encoding="utf-8") as f:
        f.write(f"Link: {link}\nRead: {today} (BrowserOS neo)\n\n{text}\n")
    print(f"saved {len(text)} characters to {saved_file}")


if __name__ == "__main__":
    main(sys.argv)
