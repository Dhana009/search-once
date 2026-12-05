"""Reads the research plugin's settings: the defaults, then the person's own file.

What is in this file:
- PLUGIN_ROOT: the plugin's folder (two levels above this file).
- load: every setting, the person's values laid over the defaults.
- user_file: where the person's own settings live.

Why: every value that may change lives in one place (requirements R14); a person changes a value in their own file,
never in the plugin. Keys never go in either file: a paid service names the environment variable holding its key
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
# Shapes of real keys: long runs of letters and digits after a known prefix.
KEY_SHAPE = re.compile(r"^(sk-|xai-|ghp_|gho_|AKIA|AIza)[A-Za-z0-9_\-]{16,}$")


def user_file() -> pathlib.Path:
    """The person's own settings file (it need not exist)."""
    return pathlib.Path(os.environ.get(USER_ENV) or USER_DEFAULT).expanduser()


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


def load() -> dict:
    """Every setting: the defaults, with the person's file laid over them.

    Raises ValueError when a value looks like a key, so a key put in a
    settings file by mistake stops the plugin instead of being used.

    A relative research_root is resolved against the folder the run starts in
    (the current folder), never the plugin's folder.
    """
    settings = json.loads(DEFAULTS.read_text(encoding="utf-8"))
    own = user_file()
    if own.is_file():
        settings = _merge(settings, json.loads(own.read_text(encoding="utf-8")))
    if key_shaped(settings):
        raise ValueError("a settings value looks like a key; keep keys in the environment")
    return settings
