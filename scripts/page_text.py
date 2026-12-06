"""Whether a read page came back empty: too little real text once links, images and data: URIs are dropped.

A page can be saved and still hold nothing to read: a YouTube channel page read without its code holds only footer
links, a Reddit page only a base64 image (trial 2026-12-06). Each such file passed the old length check (200
characters), so the route counted it as read and remembered it. This file counts what a person could read: link
labels and plain text stay, addresses, images and data: URIs go. Below automations.min_real_chars the read is empty
and route.py tries the next way.

Measured on that trial's saved files (real characters, this count): YouTube footer pages 153 to 174, Reddit image
pages 63; GitHub pages 3,000 and more, LinkedIn's Apify items 8,800 and more.

What is in this file:
- real_chars: the count.
- why_empty: why a read is empty, or "".
"""

import re

import settings

IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
DATA_URI = re.compile(r"data:[\w/+.-]+(?:;[\w=-]+)*,[A-Za-z0-9+/=%]+")
LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
TAG = re.compile(r"<[^>]+>")
ADDRESS = re.compile(r"https?://\S+")


def real_chars(text: str) -> int:
    """Characters a person could read: link labels and text kept; addresses, images, data: URIs, tags and runs of
    spaces dropped."""
    text = DATA_URI.sub(" ", IMAGE.sub(" ", text or ""))
    text = LINK.sub(lambda found: " " + found.group(1) + " ", text)
    text = ADDRESS.sub(" ", TAG.sub(" ", text))
    return len(re.sub(r"\s+", " ", text).strip())


def why_empty(text: str) -> str:
    """Why a read is empty ("the read came back empty: N characters of real text, fewer than M"), or ""."""
    least = int(settings.load()["automations"]["min_real_chars"])
    found = real_chars(text)
    return "" if found >= least else f"the read came back empty ({found} characters of real text, fewer than {least})"
