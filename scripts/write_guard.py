"""PreToolUse hook for Write and Edit: search-once's own workers write only inside the research folder.

Helpers read untrusted pages and have Write and Edit; a planted line could aim those at a plugin script, a shell
profile or Claude's settings. Claude Code passes agent_type with a subagent's tool call; for this plugin's agents
(search-once:research-helper, -checker, -writer) the target, with links and ".." resolved, must sit inside the
research_root setting or an automation's run folder (<automations folder>/<name>/runs/<run>/), never its brief.md or
state.json, else exit 2 refuses the call. Every other agent and the main session pass untouched.
"""

import json
import os
import sys

import runlog
import settings

AGENTS = ("search-once:", "research-helper", "research-checker", "research-writer")


def refused(call: dict) -> str:
    """Why this call is refused, or "" when it may go on."""
    agent = str(call.get("agent_type") or "")
    if not agent.startswith(AGENTS):
        return ""
    target = str((call.get("tool_input") or {}).get("file_path") or "")
    root = os.path.realpath(runlog.base())
    path = os.path.realpath(os.path.join(call.get("cwd") or os.getcwd(), os.path.expanduser(target)))
    auto = os.path.realpath(settings.automations_folder())

    def under(base: str) -> bool:
        try:
            return os.path.commonpath([base, path]) == base
        except ValueError:  # another drive (Windows): outside this folder
            return False

    parts = os.path.relpath(path, auto).split(os.sep) if under(auto) else []
    if target and (under(root) or (len(parts) > 3 and parts[1] == "runs")):  # <name>/runs/<run>/<file>
        return ""
    return f"search-once: {agent} may write only inside the research folder ({root}), not {target or 'no path'}"


def main() -> int:
    """Reads the hook's JSON from stdin; exit 2 with the reason refuses the write."""
    try:
        why = refused(json.load(sys.stdin))
    except Exception:  # noqa: BLE001 - a broken guard must not stop other agents' work.
        return 0
    if why:
        print(why, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
