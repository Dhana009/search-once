"""Reads the research plugin's settings: the defaults, then the person's own file.

What is in this file:
- PLUGIN_ROOT: the plugin's folder (two levels above this file).
- load: every setting, the person's values laid over the defaults.
- user_file: where the person's own settings live.
- home_values: the values set on plugboard's Home (plugin.json userConfig), as hook.sh wrote them.
- automations_folder: where the automations live (setting automations.folder, from the person's home folder).

Why: every value that may change lives in one place (requirements R14); a person changes a value in their own file,
never in the plugin. Keys never go in either file: the Apify key lives alone in ~/.config/search-once/apify-key.txt
(requirements R14, run.md section 6), and load refuses a value shaped like a key.
"""

import json
import os
import pathlib
import re
import sys

# Every script imports this file. On Windows, output to a pipe (what Claude Code reads) is in the old code page, where
# characters such as "→" cannot be printed; write UTF-8 on every system instead.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure") and (_stream.encoding or "").lower().replace("-", "") != "utf8":
        _stream.reconfigure(encoding="utf-8", errors="replace")

PLUGIN_ROOT = pathlib.Path(__file__).resolve().parents[1]
DEFAULTS = PLUGIN_ROOT / "settings" / "research.json"
USER_ENV = "SEARCH_ONCE_SETTINGS"
USER_DEFAULT = pathlib.Path("~/.config/search-once/settings.json")
# The Home switches (plugin.json userConfig), as hook.sh writes them to <data folder>/home.json: name -> (setting, read).
HOME_FILE = "home.json"
HOME_SWITCHES = {
    "depth": ("default_depth", str),
    "daily_token_cap": ("daily_cap_tokens", lambda millions: int(float(millions) * 1_000_000)),
    "browser": ("browser", lambda shown: "neo" if "neo" in str(shown).lower() else "obscura"),
}
# Shapes of real keys: long runs of letters and digits after a known prefix.
KEY_SHAPE = re.compile(r"^(sk-|xai-|ghp_|gho_|AKIA|AIza|apify_api_)[A-Za-z0-9_\-]{16,}$")


def user_file() -> pathlib.Path:
    """The person's own settings file (it need not exist)."""
    return pathlib.Path(os.environ.get(USER_ENV) or USER_DEFAULT).expanduser()


def data_folder() -> pathlib.Path:
    """The plugin's data folder: CLAUDE_PLUGIN_DATA, else the one above this venv when this is the plugin's own Python."""
    given = os.environ.get("CLAUDE_PLUGIN_DATA")
    if given:
        return pathlib.Path(given)
    above = pathlib.Path(sys.executable).parents[2] if len(pathlib.Path(sys.executable).parents) > 2 else None
    return above if above is not None and (above / ".search-once").exists() else None


def home_values() -> dict:
    """The settings the person set on plugboard's Home, as settings names; {} when none were written."""
    folder = data_folder()
    try:
        given = json.loads((folder / HOME_FILE).read_text(encoding="utf-8")) if folder else {}
    except (OSError, ValueError):
        return {}
    values = {}
    for name, (setting, read) in HOME_SWITCHES.items():
        if given.get(name) not in (None, ""):
            try:
                values[setting] = read(given[name])
            except ValueError:
                continue
    return values


def _merge(base: dict, extra: dict) -> dict:
    """base with extra laid over it; nested dicts are merged, not replaced."""
    merged = dict(base)
    for name, value in extra.items():
        if isinstance(value, dict) and isinstance(merged.get(name), dict):
            merged[name] = _merge(merged[name], value)
        else:
            merged[name] = value
    return merged


def key_shaped(value) -> list:
    """Every string inside value that looks like a secret key."""
    if isinstance(value, dict):
        return [found for item in value.values() for found in key_shaped(item)]
    if isinstance(value, list):
        return [found for item in value for found in key_shaped(item)]
    return [value] if isinstance(value, str) and KEY_SHAPE.match(value) else []


def automations_folder() -> pathlib.Path:
    """The folder holding every automation: automations.folder, read from the person's home folder unless absolute.

    Not the plugin's data folder: uninstalling the plugin deletes that, and automations must outlive it.
    """
    folder = pathlib.Path(load()["automations"]["folder"]).expanduser()
    return folder if folder.is_absolute() else pathlib.Path.home() / folder


def load() -> dict:
    """Every setting: the defaults, then the values set on plugboard's Home, then the person's own file.

    Raises ValueError when a value looks like a key, so a key put in a
    settings file by mistake stops the plugin instead of being used.

    A relative research_root is resolved against the folder the run starts in
    (the current folder), never the plugin's folder.
    """
    settings = _merge(json.loads(DEFAULTS.read_text(encoding="utf-8")), home_values())
    own = user_file()
    if own.is_file():
        settings = _merge(settings, json.loads(own.read_text(encoding="utf-8")))
    if key_shaped(settings):
        raise ValueError("a settings value looks like a key; keep keys in apify-key.txt")
    return settings
