"""PreToolUse hook for BrowserOS neo: in an automation run, only reading tools, and only the sites its brief names.

An automation run that may use neo sets SEARCH_ONCE_NEO_SITES (neo.run_env) to the hosts in its brief's Access. In such
a run this guard refuses (exit 2, with why) any neo tool that is not a reading tool (automations.neo.reading_tools)
and any page outside those hosts or their subdomains, so a planted line in a page cannot send the signed-in browser
to another site or make it act. --allowedTools already lists only the reading tools; this is the second lock. With the
variable unset (a person's own session) every call passes untouched.
"""

import json
import sys
import urllib.parse

import neo
import settings


def refused(call: dict, allowed: list) -> str:
    """Why this neo call is refused, or ""."""
    name = str(call.get("tool_name") or "")
    if not name.startswith(neo.prefix()):
        return ""
    tool = name[len(neo.prefix()):]
    if tool not in settings.load()["automations"]["neo"]["reading_tools"]:
        return f"search-once: an automation run may only read with BrowserOS neo, not use {tool}"
    given = call.get("tool_input") or {}
    if tool == "tabs" and given.get("action") == "close":
        return "search-once: an automation run never closes a tab (it may be the person's)"
    link = given.get("url")
    if not link:
        return ""
    parts = urllib.parse.urlsplit(str(link))
    host = (parts.hostname or "").lower().removeprefix("www.")
    if parts.scheme in ("http", "https") and any(host == site or host.endswith("." + site) for site in allowed):
        return ""
    return f"search-once: this automation's brief does not name {host or link}; neo may open only {', '.join(allowed)}"


def main() -> int:
    """Reads the hook's JSON from stdin; exit 2 with the reason refuses the call."""
    allowed = neo.in_env()
    if allowed is None:
        return 0
    try:
        why = refused(json.load(sys.stdin), allowed)
    except Exception:  # noqa: BLE001 - in a run that set the sites, a call the guard cannot read is refused
        why = "search-once: the neo guard could not read this call"
    if why:
        print(why, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
