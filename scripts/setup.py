"""Says whether the tools search-once installs for itself are ready (the setup part of the settings).

The tools are installed by Claude Code's documented pattern for plugin dependencies: a SessionStart hook
(scripts/hook.sh install) puts them, from deps/requirements.lock, into the plugin's data folder
(${CLAUDE_PLUGIN_DATA}/venv). This script runs with that venv's Python.

Commands:
  "<python>" "<plugin>/scripts/setup.py" check     Lists each tool: ok, or missing with what it is for. Exit 0 when
                                                   all are there, 6 when one is missing (the install is still running,
                                                   or failed: its log is ${CLAUDE_PLUGIN_DATA}/install.log).
  "<python>" "<plugin>/scripts/setup.py" install   Runs the same install as the hook, now, then checks.
"""

import importlib.util
import os
import pathlib
import shutil
import subprocess
import sys

import browser_page
import settings
import speech


def missing(values: dict = None, here: pathlib.Path = None) -> list:
    """The tools not found: programs beside this Python, modules it cannot import, and system programs."""
    values = values or settings.load()["setup"]
    here = here or pathlib.Path(sys.executable).parent
    gone = [name for name in values["programs"]
            if not ((here / name).is_file() or (here / f"{name}.exe").is_file())]  # .exe: Windows
    gone += [name for name in values["modules"] if importlib.util.find_spec(name) is None]
    gone += [name for name in values["system"] if not shutil.which(name)]
    return gone  # Obscura ("browser") is optional: installed only on the person's yes, never counted missing


def check() -> int:
    """Prints every tool's state; 0 when all are there, else 6."""
    values = settings.load()["setup"]
    gone = missing(values)
    for group in ("programs", "modules", "system", "browser"):
        for name, what in values.get(group, {}).items():
            state = "missing" if name in gone else "ok"
            if group == "browser" and browser_page.program() is None:
                state = "no build for this machine" if browser_page.no_build() else "not installed (optional)"
            print(f"{state}: {name} · {what}")
    print(f"{'ok' if speech.model_ready() else 'not installed (optional)'}: the speech model "
          f"({settings.load()['speech']['model']}) · turns the speech of a video with no captions into text")
    if gone:
        print(f"the tools install in the background at the start of a session; see "
              f"{pathlib.Path(sys.executable).parents[2] / 'install.log'}")
    return 6 if gone else 0


def install() -> int:
    """The hook's install, run now, then the check. Data folder: CLAUDE_PLUGIN_DATA, else the one above this venv when
    this is the venv's own Python; otherwise says so and installs nothing (hook.sh also refuses a foreign folder)."""
    exe = pathlib.Path(sys.executable)
    given = os.environ.get("CLAUDE_PLUGIN_DATA")
    if not given and exe.parent.parent.name != "venv":
        print("search-once: cannot tell the plugin's data folder from this Python; set CLAUDE_PLUGIN_DATA to it "
              "(~/.claude/plugins/data/…) and run again, or run this with its venv's Python")
        return 6
    data = pathlib.Path(given or exe.parents[2])
    subprocess.run(["sh", str(settings.PLUGIN_ROOT / "scripts" / "hook.sh"), "install"], check=False,
                   env=dict(os.environ, CLAUDE_PLUGIN_ROOT=str(settings.PLUGIN_ROOT), CLAUDE_PLUGIN_DATA=str(data)))
    return check()


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else "check"
    sys.exit({"check": check, "install": install}.get(command, check)())
