"""Speech to text for a video with no captions, on the person's own computer (design automations.md, 4c and 6).

Commands ("<python>" "<plugin>/scripts/speech.py" ...):
  model status | install | remove   the speech model in the plugin's data folder (install only on the person's yes,
                                     in /search-once:setup; about 0.5 GB for "small", once)
  transcribe <audio file>           the file's English text (a check: the CI runs it with the tiny model)

What is in this file:
- own_tool: a program from the plugin's own venv, never the system's (this Mac's own yt-dlp was stale and failed).
- model_folder / model_ready: where the model lives (<data folder>/whisper/<model>) and whether it is there.
- transcribe: faster-whisper on the CPU (int8): (text, "") or ("", why); another language than English is skipped
  (decision 11) when the model is at least speech.language_sure of it, else the speech is read as English.
- video_text: a video's sound, downloaded alone with the plugin's yt-dlp, then transcribed, within
  speech.max_minutes_video per video and speech.max_minutes_run per run (a ledger file in the run's folder).

Proven 2026-12-06: a 32-second Short in 8 seconds with "small", correct English. FluidVoice, fluidaudiocli and
the Mac's security command are never used: the same code runs on Mac, Linux and Windows.
"""

import argparse
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

import settings

LEDGER = "speech-seconds.txt"


def _values() -> dict:
    return settings.load()["speech"]


def own_tool(name: str) -> pathlib.Path:
    """A program beside this Python (the plugin's venv), or None. Never a program from the PATH."""
    for beside in (pathlib.Path(sys.executable).parent / name, pathlib.Path(sys.executable).parent / f"{name}.exe"):
        if beside.is_file():
            return beside
    return None


def model_folder(name: str = None) -> pathlib.Path:
    """<data folder>/whisper/<model>, or None when the data folder is not known."""
    data = settings.data_folder()
    return data / _values()["folder"] / (name or _values()["model"]) if data else None


def model_ready(name: str = None) -> bool:
    folder = model_folder(name)
    return bool(folder) and (folder / "model.bin").is_file()


def install_model(name: str = None) -> str:
    """Downloads the model once into the data folder; gives one line."""
    folder = model_folder(name)
    if folder is None:
        return "failed: the plugin's data folder is not known (run /search-once:setup)"
    if model_ready(name):
        return f"installed: the speech model ({name or _values()['model']}) is already there"
    from faster_whisper.utils import download_model  # noqa: PLC0415 - heavy; only here
    part = folder.with_name(folder.name + ".part")
    shutil.rmtree(part, ignore_errors=True)
    try:
        download_model(name or _values()["model"], output_dir=str(part))
    except Exception as error:  # noqa: BLE001 - a network failure is said in one line
        shutil.rmtree(part, ignore_errors=True)
        return f"failed: the speech model did not download ({error.__class__.__name__})"
    shutil.rmtree(folder, ignore_errors=True)
    part.rename(folder)
    size = sum(p.stat().st_size for p in folder.rglob("*") if p.is_file()) / 1e6
    return f"installed: the speech model ({name or _values()['model']}, {size:.0f} MB) in {folder.as_posix()}"


def remove_model(name: str = None) -> str:
    folder = model_folder(name)
    if folder is None or not folder.exists():
        return "not installed: the speech model"
    shutil.rmtree(folder)
    return "removed: the speech model (videos with no captions are skipped again)"


def transcribe(audio: pathlib.Path, seconds: float = None) -> tuple:
    """(text, "") for English speech in the first seconds of audio; ("", why) when the model is missing or the speech
    is in another language."""
    if not model_ready():
        return "", "no captions, and the speech model is not installed (optional: /search-once:setup)"
    from faster_whisper import WhisperModel  # noqa: PLC0415 - heavy; only here
    values = _values()
    model = WhisperModel(str(model_folder()), device="cpu", compute_type=values["compute_type"])
    clip = f"0,{seconds:.0f}" if seconds else "0"
    segments, info = model.transcribe(str(audio), language=None, clip_timestamps=clip, beam_size=values["beam_size"])
    if info.language != values["language"]:
        if getattr(info, "language_probability", 1.0) >= values["language_sure"]:
            return "", f"the speech is in another language ({info.language}); only English is read"
        # Unsure of another language: an English talk taken for Welsh at 0.51 (2026-12-06) is read as English.
        segments, info = model.transcribe(str(audio), language=values["language"], clip_timestamps=clip,
                                          beam_size=values["beam_size"])
    return " ".join(segment.text.strip() for segment in segments).strip(), ""


def _used(ledger: pathlib.Path) -> float:
    try:
        return float(ledger.read_text(encoding="utf-8").strip() or 0)
    except (OSError, ValueError):
        return 0.0


def video_text(link: str, target: pathlib.Path, ledger: pathlib.Path = None, most_seconds: float = None) -> str:
    """Writes a video's English speech to target as Markdown (title, link, text); gives "" or why not.

    At most speech.max_minutes_video of each video is read (most_seconds instead, when given: the video summaries'
    own bound); with a ledger (the run's), at most speech.max_minutes_run in all for that run."""
    values = _values()
    if not model_ready():
        return "no captions, and the speech model is not installed (optional: /search-once:setup)"
    yt = own_tool("yt-dlp")
    if yt is None:
        return "no captions, and the plugin's own yt-dlp is missing (/search-once:setup installs it)"
    left = values["max_minutes_run"] * 60 - (_used(ledger) if ledger else 0)
    if left <= 0:
        return f"no captions, and this run's {values['max_minutes_run']} minutes of speech are used up"
    seconds = min(most_seconds or values["max_minutes_video"] * 60, left)
    found = subprocess.run([str(yt), "--skip-download", "--no-playlist", "--print", "%(duration)s|%(channel)s | %(title)s",
                            link], capture_output=True, timeout=120)
    head = found.stdout.decode("utf-8", errors="replace").strip().splitlines()
    duration, _, title = (head[0] if head else "|").partition("|")
    try:
        length = float(duration)
    except ValueError:
        length = None  # unknown: read up to the bound
    if length is not None:
        seconds = min(seconds, length)
    with tempfile.TemporaryDirectory() as scratch:
        subprocess.run([str(yt), "-f", "bestaudio[ext=m4a]/bestaudio/best", "--no-playlist", "-o",
                        str(pathlib.Path(scratch) / "sound.%(ext)s"), link], capture_output=True, timeout=600)
        sound = sorted(pathlib.Path(scratch).glob("sound.*"))
        if not sound:
            return "no captions, and its sound could not be downloaded"
        text, why = transcribe(sound[0], seconds)
    if why:
        return why
    if ledger is not None:
        ledger.parent.mkdir(parents=True, exist_ok=True)
        ledger.write_text(f"{_used(ledger) + seconds:.0f}\n", encoding="utf-8")
    cut = f" (the first {round(seconds / 60, 1):g} minutes)" if length is None or seconds < length else ""
    target.write_text(f"# {title.strip()}\n\nLink: {link}\n\nSpoken text{cut}, transcribed on this computer:\n\n{text}\n",
                      encoding="utf-8")
    return ""


def main(arguments: list) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("model").add_argument("action", choices=("status", "install", "remove"))
    sub.add_parser("transcribe").add_argument("audio")
    given = parser.parse_args(arguments)
    if given.command == "transcribe":
        text, why = transcribe(pathlib.Path(given.audio))
        print(text or f"skipped: {why}")
        return 0 if text else 1
    if given.action == "install":
        line = install_model()
    elif given.action == "remove":
        line = remove_model()
    else:
        line = (f"installed: the speech model ({_values()['model']})" if model_ready()
                else f"not installed: the speech model ({_values()['model']}, about {_values()['size_mb']} MB; optional)")
    print(line)
    return 1 if line.startswith("failed") else 0


if __name__ == "__main__":
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    sys.exit(main(sys.argv[1:]))
