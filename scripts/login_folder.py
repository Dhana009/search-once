"""The person's Claude Code login folder, kept for runs a scheduler starts (launchd, Task Scheduler, systemd, cron).

A scheduler starts a run with almost no environment, so claude -p finds no CLAUDE_CONFIG_DIR and says "Not logged in"
(verified 2026-12-06 with env -i claude -p; the old AI digest died of this). automate.py add and schedule install
record the folder, only when it is set, in a plain file in the plugin's data folder (not the automations folder);
every headless run passes it on.

What is in this file:
- record: writes the CLAUDE_CONFIG_DIR of this moment to <data folder>/claude-config-dir (nothing when it is not set).
- folder: the login folder a run uses: CLAUDE_CONFIG_DIR when set, else the recorded one, else "".
- run_env: the environment for a claude -p subprocess, with that folder.
- not_logged_in: whether a run's output says it had no login.
- preflight: claude auth status before anything is read or spent (no model call): why the run cannot log in, or "".
- short: the folder's last two parts, for a notice (never the whole path).
"""

import json
import os
import pathlib
import re
import subprocess

import settings

FILE = "claude-config-dir"
VARIABLE = "CLAUDE_CONFIG_DIR"
NOT_LOGGED_IN = re.compile(r"not logged in|please run /login|invalid api key", re.I)


def _file() -> pathlib.Path:
    folder = settings.data_folder()
    return folder / FILE if folder else None


def record() -> str:
    """Writes the current CLAUDE_CONFIG_DIR to the data folder; gives it, or "" when there was nothing to write."""
    given, path = os.environ.get(VARIABLE, "").strip(), _file()
    if not given or path is None:
        return ""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(given + "\n", encoding="utf-8", newline="\n")
    return given


def folder() -> str:
    """CLAUDE_CONFIG_DIR when set, else the recorded folder, else "" (Claude Code's own default, ~/.claude)."""
    given = os.environ.get(VARIABLE, "").strip()
    if given:
        return given
    path = _file()
    try:
        return path.read_text(encoding="utf-8").strip() if path else ""
    except OSError:
        return ""


def run_env() -> dict:
    """This process's environment, with the login folder set when one is known."""
    env = dict(os.environ)
    found = folder()
    if found:
        env[VARIABLE] = found
    return env


def not_logged_in(output: str) -> bool:
    """True when a claude -p output says it had no login."""
    return bool(NOT_LOGGED_IN.search(output or ""))


def preflight(claude: str) -> str:
    """Why claude has no login with this folder ("login: run /login in the config folder X"), or "" when it has one
    or the check itself could not tell (the run's own output is checked too). Runs before the sources are read, so a
    logged-out run never spends Apify money (a side review's find, 2026-12-06)."""
    try:
        done = subprocess.run([claude, "auth", "status"], capture_output=True, text=True, timeout=30,
                              env=run_env(), check=False)
        found = json.loads(done.stdout or "{}")
    except (OSError, ValueError, subprocess.SubprocessError):
        return ""
    if isinstance(found, dict) and found.get("loggedIn") is False:
        return f"login: run /login in the config folder {short()}"
    return ""


def short(path: str = None) -> str:
    """The login folder's last two parts ("home/.claude"), or "~/.claude" for the default."""
    path = folder() if path is None else path
    if not path:
        return "~/.claude"
    return "/".join(pathlib.PurePath(path.replace("\\", "/")).parts[-2:])
