"""Reads one page in BrowserOS neo by code, read only, for route.py's neo step (design automations.md, 4c and 5).

The trial of 2026-12-06 handed eleven X pages to the run's model to read with neo's tools; the model read none of them
("budget kept small") and said so only in its own output. So code reads them now, like every other way: it speaks
neo's MCP over HTTP (the address in the person's Claude Code settings, neo.server), opens its own tab on the source's
link, waits for the page, reads its text as Markdown (not a full snapshot), and closes that tab. It uses only tabs
(new, and close on its own tab), wait and read: never a click, typing or page code. The run's model gets no browser.

Before the first page of a site with an account check (automations.neo.account_by_site), code reads which account is
signed in, once per run; a site where none can be told is not read, and each of its sources is skipped with why.

What is in this file:
- Session: one MCP session with neo (call, open, read_page, close).
- page_text: the page's own text from a read answer, without neo's wrappers and runs of spaces.
- account: the signed-in account on a page, by the site's check, or "".
- Reader: what route.py uses: read(link, target) gives "" or why; accounts lists what was checked.
"""

import json
import re
import urllib.error
import urllib.parse
import urllib.request

import neo
import settings

PROTOCOL = "2025-06-18"
WRAPPED = re.compile(r"\[UNTRUSTED_PAGE_CONTENT nonce=(\w+)[^\]]*\][^\n]*\n(.*?)\[END_UNTRUSTED_PAGE_CONTENT nonce=\1\]",
                     re.S)


def _values() -> dict:
    return settings.load()["automations"]["neo"]


def _site(link: str) -> str:
    return (urllib.parse.urlsplit(link).hostname or "").lower().removeprefix("www.").removeprefix("old.")


def _by_site(table: dict, link: str):
    """The value for this link's host (or a host it is part of) in a table keyed by host; None when none."""
    host = _site(link)
    for known, value in table.items():
        if host == known or host.endswith("." + known):
            return value
    return None


class Session:
    """One MCP session with neo over HTTP (JSON or an event stream back)."""

    def __init__(self, url: str, timeout: float):
        self.url, self.timeout, self.id, self.number = url, timeout, None, 0
        self._send("initialize", {"protocolVersion": PROTOCOL, "capabilities": {},
                                  "clientInfo": {"name": "search-once", "version": "1"}})
        self._send("notifications/initialized", None, notify=True)

    def _send(self, method: str, params, notify: bool = False) -> dict:
        self.number += 1
        body = {"jsonrpc": "2.0", "method": method, **({} if params is None else {"params": params}),
                **({} if notify else {"id": self.number})}
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if self.id:
            headers["Mcp-Session-Id"] = self.id
        request = urllib.request.Request(self.url, json.dumps(body).encode("utf-8"), headers, method="POST")
        with urllib.request.urlopen(request, timeout=self.timeout) as answer:  # noqa: S310 - neo's own local address
            self.id = answer.headers.get("Mcp-Session-Id") or self.id
            kind, raw = answer.headers.get("Content-Type", ""), answer.read().decode("utf-8", errors="replace")
        if notify:
            return {}
        if "event-stream" in kind:
            raw = [line[5:].strip() for line in raw.splitlines() if line.startswith("data:")][-1]
        found = json.loads(raw)
        if "error" in found:
            raise RuntimeError(f"neo said: {found['error'].get('message', 'an error')}")
        return found.get("result", {})

    def call(self, tool: str, given: dict) -> str:
        """One neo tool; its text answer. Raises RuntimeError when neo says the call failed."""
        result = self._send("tools/call", {"name": tool, "arguments": given})
        text = "\n".join(part.get("text", "") for part in result.get("content", []) if part.get("type") == "text")
        if result.get("isError"):
            raise RuntimeError(f"neo's {tool} failed: {text[:200]}")
        return text

    def open(self, link: str) -> int:
        found = re.search(r"opened page (\d+)", self.call("tabs", {"action": "new", "url": link}))
        if not found:
            raise RuntimeError("neo opened no tab")
        return int(found.group(1))

    def wait(self, page: int, link: str) -> None:
        ready = _by_site(_values()["ready_by_site"], link)
        given = {"page": page, "for": "selector", "value": ready} if ready else \
            {"page": page, "for": "time", "value": int(_values()["settle_seconds"] * 1000)}
        try:
            self.call("wait", dict(given, timeout=int(_values()["page_seconds"] * 1000)))
        except RuntimeError:
            pass  # a page that never showed its marker is read as it is; the empty check judges it

    def read(self, page: int, form: str, selector: str = None) -> str:
        return page_text(self.call("read", {"page": page, "format": form, **({"selector": selector} if selector
                                                                            else {})}))

    def close(self, page: int) -> None:
        try:
            self.call("tabs", {"action": "close", "page": page})
        except (RuntimeError, OSError, ValueError):
            pass


def page_text(answer: str) -> str:
    """The page's own text inside neo's untrusted-content markers (all of the answer when it has none), with runs of
    spaces made one and blank lines kept to one."""
    parts = [found.group(2) for found in WRAPPED.finditer(answer)] or [answer]
    text = "\n".join(parts).replace("(empty)", "")
    text = re.sub(r"[ \t\u00a0]{2,}", " ", text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


def account(links: str, pattern: str) -> str:
    """The account a site's links name as signed in (the first match of the site's pattern, group 1), or ""."""
    for address in re.findall(r"\]\((\S+?)\)", links):
        found = re.match(pattern, address)
        if found:
            return found.group(1)
    return ""


class Reader:
    """Reads pages in neo for one run; one session, one account check per site."""

    def __init__(self):
        self.session = None
        self.accounts = {}  # site -> account ("" when none could be told)

    def _session(self) -> Session:
        if self.session is None:
            self.session = Session(neo.server()["url"], float(_values()["page_seconds"]) + 15)
        return self.session

    def read(self, link: str, target) -> str:
        """Reads link into target as Markdown: "" when done, else why not."""
        try:
            try:
                page = self._session().open(link)
            except RuntimeError:
                # neo ties a session's tabs to a group it may drop once that group's last tab closes
                # ("group_out_of_scope", trial 2026-12-06): one fresh session, then give up.
                self.session = None
                page = self._session().open(link)
            session = self.session
            try:
                session.wait(page, link)
                check = _by_site(_values()["account_by_site"], link)
                site = _site(link)
                if check and site not in self.accounts:
                    self.accounts[site] = account(session.read(page, "links", check["selector"]), check["pattern"])
                if check and not self.accounts[site]:
                    return f"neo is not signed in to {site} (or the account could not be told), so it was not read"
                selector = _by_site(_values()["read_by_site"], link)
                text = session.read(page, "markdown", selector) if selector else ""
                if not text.strip():
                    text = session.read(page, "markdown")
            finally:
                session.close(page)
        except (OSError, ValueError, RuntimeError, urllib.error.URLError) as error:
            return f"neo could not read it ({error.__class__.__name__}: {str(error)[:120]})"
        target.write_text(f"# {link}\n\n{text}\n", encoding="utf-8", newline="\n")
        return ""
