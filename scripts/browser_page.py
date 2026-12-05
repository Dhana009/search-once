"""A web page through Obscura, the browser search-once installs for a page that needs one, as Markdown of its article.

Used by save.py when the usual saver got no real text (a page that appears only after the site runs its own code) and
the Browser setting is Obscura. Obscura (deps/obscura.txt) lives in the plugin's data folder, beside the venv; it opens
the page with no window and no accounts and hands back the HTML after the page's code ran. Obscura cannot keep only the
article (its --selector waits for an element), so this keeps it: <article>, else <main>, else the body, without
menus, scripts and footers, as Markdown.

Functions:
- program: Obscura's path, or None when it is not installed (setup then says so).
- article_markdown: the article of an HTML page as Markdown.
- fetch: a page into a Markdown file; False when Obscura is missing or the page did not open.
"""

import os
import pathlib
import re
import subprocess
import sys

DROP = ("script", "style", "noscript", "nav", "header", "footer", "aside", "form", "svg", "iframe")


def program() -> pathlib.Path:
    """Obscura in the plugin's data folder (<data>/venv/<bin>/python -> <data>/obscura), or None."""
    path = pathlib.Path(sys.executable).parents[2] / "obscura" / ("obscura.exe" if os.name == "nt" else "obscura")
    return path if path.is_file() else None


def no_build() -> bool:
    """True on a machine Obscura has no build for: hook.sh wrote its version file but there is no program to install."""
    return program() is None and (pathlib.Path(sys.executable).parents[2] / "obscura" / "version").is_file()


def article_markdown(html: str) -> str:
    """The page's article as Markdown: <article>, else <main>, else the body, with menus, scripts and footers gone."""
    import bs4  # noqa: PLC0415  only here: setup.py's check imports this file before the packages may be there
    import markdownify  # noqa: PLC0415
    soup = bs4.BeautifulSoup(html, "html.parser")
    for tag in soup(DROP):
        tag.decompose()
    part = soup.find("article") or soup.find("main") or soup.find(attrs={"role": "main"}) or soup.body or soup
    text = markdownify.markdownify(str(part), heading_style="ATX")
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


def fetch(link: str, target: pathlib.Path, timeout: int = 120) -> bool:
    """Opens link in Obscura and writes its article to target as Markdown; False when it could not."""
    obscura = program()
    if obscura is None:
        return False
    try:
        done = subprocess.run([str(obscura), "fetch", link, "--dump", "html"], capture_output=True, timeout=timeout)
    except (subprocess.TimeoutExpired, OSError):
        return False  # save.py then writes the blocked row, as for any page it could not read
    if done.returncode != 0 or not done.stdout.strip():
        return False
    target.write_text(article_markdown(done.stdout.decode("utf-8", errors="replace")), encoding="utf-8")
    return True
