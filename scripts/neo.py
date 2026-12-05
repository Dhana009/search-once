"""BrowserOS neo for an unattended run, read only (design automations.md, section 5).

An automation whose Access names neo gets, for that run only: an --mcp-config with neo alone (with
--strict-mcp-config), only neo's reading tools in --allowedTools (open a tab, go to a page, read, snapshot,
screenshot; never click, type, fill or run page code), and the site guard (neo_guard.py), which refuses neo going to
any site not named in the brief's Access, and any tab the run did not open itself (owned).

What is in this file:
- server: neo's entry in the person's Claude Code MCP settings (<config>/.claude.json, user scope), or None.
- running: whether neo answers at its address now (a source read by neo is skipped when it does not).
- mcp_config: writes <run folder>/neo-mcp.json with neo alone; gives its path.
- tools: the reading tools, as --allowedTools names.
- sites: the hosts the guard lets neo open (every link in Access), and SITES_ENV, how the run passes them on.
"""

import json
import os
import pathlib
import re
import socket
import tempfile
import urllib.parse

import login_folder
import settings

SITES_ENV = "SEARCH_ONCE_NEO_SITES"
CONFIG = "neo-mcp.json"


def _values() -> dict:
    return settings.load()["automations"]["neo"]


def _settings_file() -> pathlib.Path:
    """Claude Code's .claude.json: inside CLAUDE_CONFIG_DIR when set (or recorded), else ~/.claude.json."""
    folder = login_folder.folder()
    return pathlib.Path(folder) / ".claude.json" if folder else pathlib.Path.home() / ".claude.json"


def server() -> dict:
    """neo's MCP entry ({"type": "http", "url": ...}), or None when the person has not connected it."""
    try:
        found = json.loads(_settings_file().read_text(encoding="utf-8")).get("mcpServers", {})
    except (OSError, ValueError, AttributeError):
        return None
    entry = found.get(_values()["server"]) if isinstance(found, dict) else None
    return entry if isinstance(entry, dict) and entry.get("url") else None


def running(entry: dict = None) -> bool:
    """True when something answers at neo's address (a TCP connect, nothing sent)."""
    entry = entry or server()
    if not entry:
        return False
    parts = urllib.parse.urlsplit(entry["url"])
    try:
        with socket.create_connection((parts.hostname, parts.port or (443 if parts.scheme == "https" else 80)),
                                      timeout=float(_values()["connect_seconds"])):
            return True
    except OSError:
        return False


def why_not() -> str:
    """Why neo cannot read now, or ""."""
    entry = server()
    if entry is None:
        return "not connected to Claude Code (/search-once:setup, step 5)"
    if not running(entry):
        return "not running (open it, signed in)"
    return ""


def mcp_config(run_folder: pathlib.Path) -> pathlib.Path:
    """<run folder>/neo-mcp.json with neo alone, for claude -p --mcp-config."""
    path = run_folder / CONFIG
    path.write_text(json.dumps({"mcpServers": {_values()["server"]: server()}}, indent=1) + "\n", encoding="utf-8",
                    newline="\n")
    return path


def owned(call: dict, add: bool = False) -> list:
    """Page ids (text) of the tabs this session's run opened; add=True first records the one in this call's answer."""
    path = pathlib.Path(tempfile.gettempdir()) / ("search-once-neo-" + re.sub(r"\W", "_", str(call.get("session_id"))))
    ids = path.read_text(encoding="utf-8").split() if path.exists() else []
    found = re.search(r"(?i)\b(?:page|tab)[ _-]?(?:id)?\W{1,6}(\d+)", json.dumps(call.get("tool_response")))
    if add and found:
        path.write_text(" ".join(ids + [found.group(1)]), encoding="utf-8")
    return ids


def prefix() -> str:
    return f"mcp__{_values()['server']}__"


def tools() -> list:
    """neo's reading tools as --allowedTools names."""
    return [prefix() + name for name in _values()["reading_tools"]]


def sites(brief: dict) -> list:
    """Every host named in the brief's Access, lower case, without www."""
    found = []
    for row in brief["access"]:
        host = (urllib.parse.urlsplit(row.get("link", "")).hostname or "").lower().removeprefix("www.")
        if host and host not in found:
            found.append(host)
    return found


def run_env(brief: dict) -> dict:
    """The run's environment with the guard's sites set."""
    env = login_folder.run_env()
    env[SITES_ENV] = json.dumps(sites(brief))
    return env


def in_env() -> list:
    """The sites the guard allows in this run, or None when this is not a run that set them (a person's session)."""
    given = os.environ.get(SITES_ENV)
    if given is None:
        return None
    try:
        found = json.loads(given)
    except ValueError:
        return []
    return [str(s) for s in found] if isinstance(found, list) else []
