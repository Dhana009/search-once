"""The one entry in each system's own scheduler that runs automate.py tick (design automations.md, section 1).

  Mac      a launchd agent: ~/Library/LaunchAgents/<label>.plist, StartInterval every tick_minutes, RunAtLoad
  Windows  a Task Scheduler task: every tick_minutes and at logon, StartWhenAvailable (a missed start runs as soon
           as possible), one at a time
  Linux    a systemd user timer: OnCalendar every tick_minutes with Persistent=true, and OnStartupSec at login;
           else (no systemd user manager) two crontab lines, every tick_minutes and @reboot

The entry starts the plugin's own Python with a small launcher kept in the plugin's data folder (tick.py), never a
shell. The plugin's own folder changes with every version, so the launcher reads it from <data>/plugin-root, which
hook.sh writes at every session start. The launcher also carries what the run needs and a scheduler does not give:
the PATH (to find claude), CLAUDE_CONFIG_DIR (the person's login) and SEARCH_ONCE_SETTINGS, as they were at install.
All catch-up logic is in due.py, the same on every system; tick is idempotent, so running it more often is harmless.
"""

import json
import os
import pathlib
import platform
import plistlib
import shutil
import subprocess
import sys
from xml.sax.saxutils import escape

import settings

LABEL = "com.search-once.tick"
TASK = "search-once-tick"
UNIT = "search-once-tick"
CRON_MARK = "# search-once-tick"
LAUNCHER = "tick.py"
ROOT_FILE = "plugin-root"
CARRIED = ("PATH", "CLAUDE_CONFIG_DIR", "SEARCH_ONCE_SETTINGS", "HOME", "USERPROFILE", "LANG")

LAUNCHER_TEXT = '''"""search-once's scheduled tick: runs automate.py tick from the plugin's current folder (scheduler.py writes this)."""
import json
import os
import pathlib
import runpy
import sys

HERE = pathlib.Path(__file__).resolve().parent
os.environ.update(json.loads({env!r}))
os.environ["CLAUDE_PLUGIN_DATA"] = str(HERE)
ROOT = (HERE / {root_file!r}).read_text(encoding="utf-8").strip()
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.argv = [os.path.join(ROOT, "scripts", "automate.py"), "tick"]
runpy.run_path(sys.argv[0], run_name="__main__")
'''


def system() -> str:
    """mac, windows or linux."""
    name = platform.system().lower()
    return "mac" if name == "darwin" else "windows" if name.startswith(("win", "cygwin", "msys")) else "linux"


def _python(data: pathlib.Path, kind: str) -> str:
    """The plugin's own Python; on Windows pythonw.exe when there, so no window opens every half hour."""
    if kind == "windows":
        for name in ("pythonw.exe", "python.exe"):
            if (data / "venv" / "Scripts" / name).is_file():
                return str(data / "venv" / "Scripts" / name)
    return str(data / "venv" / "bin" / "python")


def write_launcher(data: pathlib.Path) -> pathlib.Path:
    """Writes tick.py and plugin-root into the data folder; gives the launcher's path."""
    env = {name: os.environ[name] for name in CARRIED if os.environ.get(name)}
    data.mkdir(parents=True, exist_ok=True)
    (data / ROOT_FILE).write_text(settings.PLUGIN_ROOT.as_posix() + "\n", encoding="utf-8", newline="\n")
    path = data / LAUNCHER
    path.write_text(LAUNCHER_TEXT.format(env=json.dumps(env), root_file=ROOT_FILE), encoding="utf-8", newline="\n")
    return path


def plist(python: str, launcher: str, minutes: int, log: str) -> bytes:
    return plistlib.dumps({"Label": LABEL, "ProgramArguments": [python, launcher], "StartInterval": minutes * 60,
                           "RunAtLoad": True, "StandardOutPath": log, "StandardErrorPath": log,
                           "ProcessType": "Background"})


def task_xml(python: str, launcher: str, minutes: int) -> str:
    """A Task Scheduler task: every minutes from install and at logon; a missed start runs when it can."""
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>search-once: runs automations that are due</Description></RegistrationInfo>
  <Triggers>
    <TimeTrigger><StartBoundary>2026-01-01T00:00:00</StartBoundary><Enabled>true</Enabled>
      <Repetition><Interval>PT{minutes}M</Interval><StopAtDurationEnd>false</StopAtDurationEnd></Repetition>
    </TimeTrigger>
    <LogonTrigger><Enabled>true</Enabled></LogonTrigger>
  </Triggers>
  <Settings>
    <StartWhenAvailable>true</StartWhenAvailable>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <ExecutionTimeLimit>PT2H</ExecutionTimeLimit>
    <Enabled>true</Enabled>
  </Settings>
  <Actions Context="Author">
    <Exec><Command>{escape(python)}</Command><Arguments>"{escape(launcher)}"</Arguments></Exec>
  </Actions>
</Task>
"""


def _quoted(text: str) -> str:
    """A path quoted for a systemd ExecStart or a crontab line."""
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def systemd_units(python: str, launcher: str, minutes: int) -> dict:
    service = (f"[Unit]\nDescription=search-once: runs automations that are due\n\n[Service]\nType=oneshot\n"
               f"ExecStart={_quoted(python)} {_quoted(launcher)}\n")
    timer = (f"[Unit]\nDescription=search-once: every {minutes} minutes and at login\n\n[Timer]\n"
             f"OnCalendar=*:0/{minutes}\nOnStartupSec=2min\nPersistent=true\n\n[Install]\nWantedBy=timers.target\n")
    return {f"{UNIT}.service": service, f"{UNIT}.timer": timer}


def cron_lines(python: str, launcher: str, minutes: int) -> list:
    command = f"{_quoted(python)} {_quoted(launcher)}"
    return [f"*/{minutes} * * * * {command} {CRON_MARK}", f"@reboot {command} {CRON_MARK}"]


def _uid() -> int:
    """This user's id for launchctl's gui/<uid> domain (only a Mac reaches it; 0 elsewhere, for the tests)."""
    return os.getuid() if hasattr(os, "getuid") else 0


def _run(command: list, **options) -> subprocess.CompletedProcess:
    return subprocess.run(command, capture_output=True, text=True, check=False, **options)


class Scheduler:
    """install, remove and status on one system; home and run are swappable so tests never touch the real one."""

    def __init__(self, kind: str = None, home: pathlib.Path = None, data: pathlib.Path = None, run=None):
        self.kind = kind or system()
        self.home = home or pathlib.Path.home()
        self.data = data or settings.data_folder()
        self.run = run or _run
        self.minutes = settings.load()["automations"]["tick_minutes"]

    def _plist_path(self) -> pathlib.Path:
        return self.home / "Library" / "LaunchAgents" / f"{LABEL}.plist"

    def _unit_folder(self) -> pathlib.Path:
        return self.home / ".config" / "systemd" / "user"

    def _systemd(self) -> bool:
        return shutil.which("systemctl") is not None and self.run(["systemctl", "--user", "show-environment"]).returncode == 0

    def install(self) -> str:
        if self.data is None:
            raise RuntimeError("the plugin's data folder is not known (run with the plugin's own Python, or set "
                               "CLAUDE_PLUGIN_DATA)")
        launcher = str(write_launcher(self.data))
        python = _python(self.data, self.kind)
        if self.kind == "mac":
            path = self._plist_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(plist(python, launcher, self.minutes, str(self.data / "tick-scheduler.log")))
            domain = f"gui/{_uid()}"
            self.run(["launchctl", "bootout", f"{domain}/{LABEL}"])
            done = self.run(["launchctl", "bootstrap", domain, str(path)])
            if done.returncode != 0:
                done = self.run(["launchctl", "load", "-w", str(path)])
            return self._done(done, f"launchd agent {LABEL}")
        if self.kind == "windows":
            path = self.data / f"{TASK}.xml"
            path.write_text(task_xml(python, launcher, self.minutes), encoding="utf-16")
            return self._done(self.run(["schtasks", "/Create", "/TN", TASK, "/XML", str(path), "/F"]),
                              f"Task Scheduler task {TASK}")
        if self._systemd():
            folder = self._unit_folder()
            folder.mkdir(parents=True, exist_ok=True)
            for name, text in systemd_units(python, launcher, self.minutes).items():
                (folder / name).write_text(text, encoding="utf-8", newline="\n")
            self.run(["systemctl", "--user", "daemon-reload"])
            return self._done(self.run(["systemctl", "--user", "enable", "--now", f"{UNIT}.timer"]),
                              f"systemd user timer {UNIT}")
        lines = [line for line in self._crontab() if CRON_MARK not in line] + cron_lines(python, launcher,
                                                                                          self.minutes)
        return self._done(self.run(["crontab", "-"], input="\n".join(lines) + "\n"), "crontab lines")

    def _crontab(self) -> list:
        found = self.run(["crontab", "-l"])
        return found.stdout.splitlines() if found.returncode == 0 else []

    @staticmethod
    def _done(done: subprocess.CompletedProcess, what: str) -> str:
        if done.returncode != 0:
            raise RuntimeError(f"{what} not installed: {(done.stderr or done.stdout).strip()[:300]}")
        return what

    def remove(self) -> str:
        if self.kind == "mac":
            self.run(["launchctl", "bootout", f"gui/{_uid()}/{LABEL}"])
            self._plist_path().unlink(missing_ok=True)
            return f"launchd agent {LABEL}"
        if self.kind == "windows":
            self.run(["schtasks", "/Delete", "/TN", TASK, "/F"])
            return f"Task Scheduler task {TASK}"
        removed = []
        if (self._unit_folder() / f"{UNIT}.timer").exists():
            self.run(["systemctl", "--user", "disable", "--now", f"{UNIT}.timer"])
            for name in (f"{UNIT}.service", f"{UNIT}.timer"):
                (self._unit_folder() / name).unlink(missing_ok=True)
            self.run(["systemctl", "--user", "daemon-reload"])
            removed.append(f"systemd user timer {UNIT}")
        lines = self._crontab()
        if any(CRON_MARK in line for line in lines):
            kept = [line for line in lines if CRON_MARK not in line]
            self.run(["crontab", "-"], input="\n".join(kept) + ("\n" if kept else ""))
            removed.append("crontab lines")
        return " and ".join(removed) or "nothing (no entry was installed)"

    def status(self) -> str:
        """"installed: <what>" or "not installed"."""
        if self.kind == "mac":
            on = self._plist_path().exists() and self.run(
                ["launchctl", "print", f"gui/{_uid()}/{LABEL}"]).returncode == 0
            return f"installed: launchd agent {LABEL}" if on else "not installed"
        if self.kind == "windows":
            on = self.run(["schtasks", "/Query", "/TN", TASK]).returncode == 0
            return f"installed: Task Scheduler task {TASK}" if on else "not installed"
        if (self._unit_folder() / f"{UNIT}.timer").exists() and self.run(
                ["systemctl", "--user", "is-enabled", f"{UNIT}.timer"]).returncode == 0:
            return f"installed: systemd user timer {UNIT}"
        if any(CRON_MARK in line for line in self._crontab()):
            return "installed: crontab lines"
        return "not installed"


def main(action: str) -> int:
    """automate.py schedule install | remove | status."""
    one = Scheduler()
    try:
        if action == "install":
            import login_folder  # here: only install records it
            login_folder.record()  # the run a scheduler starts has no CLAUDE_CONFIG_DIR of its own
            print(f"installed: {one.install()}; it runs automate.py tick every {one.minutes} minutes and at login")
        elif action == "remove":
            print(f"removed: {one.remove()}")
        else:
            state = one.status()
            print(state)
            return 0 if state.startswith("installed") else 1
    except (RuntimeError, OSError) as error:
        print(f"failed: {error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "status"))
