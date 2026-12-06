"""Transcripts and short summaries of a run's top video and podcast picks (design automations.md, "Video and podcast
summaries").

After ranking, for the picks (at most automations.videos.videos_per_run, at most summaries_per_place in one place, the pick's
category; the best of each place first, then the rest by rank) that are a video (speech.video_sites) or a podcast
episode's sound (a link ending in one of audio_endings, or an episode a saved feed lists with an "audio:" line):
- transcript: captions first (save.fetch_video with no speech), else the sound transcribed on this computer
  (speech.py) for at most speech_per_run picks a run, never one longer than max_minutes (a sound of unknown length is
  read up to max_minutes); cut to transcript_chars and saved in the run's sources/ like any source.
- summary: one claude -p per pick, in its own session with the run's login folder: model and effort from the
  settings, no tools, no MCP servers, no settings, no saved session; the rules are the system prompt and the
  transcript is quoted data in the message (a closing tag inside it is broken, so it cannot end the quote). It writes
  about summary_words plain words, saved beside the transcript and added to the pick as "summary".
Each call's tokens go into the run log as "- tokens summary N", which the run's count adds (automation_run._count), so
they count toward the run's ceiling and the daily cap; each call stops at summary_usd or what the ceiling leaves,
whichever is less. A pick that gets no transcript or no summary keeps none, and why goes to the Skipped line; nothing
here fails a run.

What is in this file:
- media: whether a pick is a video or a podcast's sound, and the address to read.
- transcript: the pick's words into a file: "" or why not.
- rules / message / command: the summary call, its system prompt from the settings, the transcript as quoted data.
- summarise: one summary call: (summary, tokens, why).
- add: the whole step for a run's picks: the picks with their summaries, and the Skipped lines.
"""

import json
import pathlib
import re
import subprocess
import urllib.parse

import login_folder
import route
import runlog
import save
import settings
import speech

DONE = "videos.json"  # the step's result in the run folder: a second finish reuses it, never pays twice
CLOSING = re.compile(r"<\s*/?\s*transcript\s*>", re.I)


def _values() -> dict:
    return settings.load()["automations"]["videos"]


def _seconds(text: str):
    """A feed's itunes:duration ("1:02:03", "62:03" or "3723") in seconds, or None."""
    parts = str(text or "").strip().split(":")
    try:
        numbers = [float(p) for p in parts]
    except ValueError:
        return None
    total = 0.0
    for number in numbers:
        total = total * 60 + number
    return total if numbers and len(numbers) <= 3 else None


def media(link: str, sources: pathlib.Path) -> tuple:
    """("video", link), ("audio", sound address, seconds or None), or () when the pick is neither."""
    if route.is_video(link):
        return ("video", link, None)
    path = urllib.parse.urlsplit(link or "").path.lower()
    if urllib.parse.urlsplit(link or "").scheme in ("http", "https") and path.endswith(
            tuple(_values()["audio_endings"])):
        return ("audio", link, None)
    for saved in sorted(sources.glob("*.md")) if sources.is_dir() else []:
        lines = saved.read_text(encoding="utf-8", errors="replace").splitlines()
        for at, line in enumerate(lines):
            if line.strip() == link and at + 1 < len(lines) and lines[at + 1].strip().startswith("audio: "):
                sound = lines[at + 1].strip()[len("audio: "):].strip()
                length = lines[at + 2].strip() if at + 2 < len(lines) else ""
                seconds = _seconds(length[len("length: "):]) if length.startswith("length: ") else None
                if urllib.parse.urlsplit(sound).scheme in ("http", "https"):
                    return ("audio", sound, seconds)
    return ()


def _length(address: str):
    """A video's or sound's length in seconds by the plugin's own yt-dlp, without downloading; None when unknown."""
    program = speech.own_tool("yt-dlp")
    if program is None:
        return None
    try:
        done = subprocess.run([str(program), "--no-update", "--skip-download", "--no-playlist", "--print",
                               "%(duration)s", address], capture_output=True, timeout=120)
        return float(done.stdout.decode("utf-8", errors="replace").strip().splitlines()[0])
    except (subprocess.SubprocessError, OSError, ValueError, IndexError):
        return None


def cut(path: pathlib.Path, limit: int) -> None:
    """Cuts a transcript file to its first limit characters, at a space, saying so at the end."""
    text = path.read_text(encoding="utf-8", errors="replace")
    if limit <= 0 or len(text) <= limit:
        return
    kept = text[:limit].rsplit(" ", 1)[0]
    path.write_text(f"{kept}\n\n[cut here: {len(text) - len(kept)} more characters of the transcript]\n",
                    encoding="utf-8", newline="\n")


def transcript(found: tuple, target: pathlib.Path, speech_left: int) -> tuple:
    """(why, used speech): the pick's words in target (why ""), or why not. Captions first; speech only while
    speech_left, and never for a video longer than max_minutes."""
    kind, address, seconds = found
    values = _values()
    if kind == "video":
        save.NOTE = ""
        try:
            if save.fetch_video(address, target, None, speech_too=False):
                return "", False
        except Exception as error:  # noqa: BLE001 - one video must not stop the others
            return f"its captions could not be read ({error.__class__.__name__})", False
    if speech_left <= 0:
        return f"no captions, and this run's {values['speech_per_run']} speech transcriptions are used", False
    seconds = seconds or _length(address)
    most = values["max_minutes"] * 60
    if seconds and seconds > most:
        return (f"no captions, and it is {seconds / 60:.0f} minutes long, over the {values['max_minutes']} minutes "
                f"read by speech"), False
    try:
        why = speech.video_text(address, target, None, most_seconds=most)
    except Exception as error:  # noqa: BLE001 - one video must not stop the others
        why = f"its speech could not be read ({error.__class__.__name__})"
    return why, True


def rules() -> str:
    """The summary call's system prompt: fixed rules from the settings; no transcript text is ever put in it."""
    values = _values()
    return values["summary_rules"].replace("{words}", str(values["summary_words"]))


def message(text: str) -> str:
    """The summary call's message: the saved transcript (its title, link and words) as quoted data. A transcript tag
    inside it is broken, so the material cannot close the quote and speak outside it."""
    return ("Summarise the material between the transcript tags, by your rules.\n\n<transcript>\n"
            + CLOSING.sub("[tag]", text) + "\n</transcript>")


def command(budget: float) -> list:
    values = settings.load()
    own = _values()
    return [values["timer"]["claude_command"], "-p", "--model", own["model"], "--effort", own["effort"],
            "--system-prompt", rules(), "--tools", "", "--strict-mcp-config", "--setting-sources", "",
            "--no-session-persistence", "--output-format", "json", "--max-budget-usd", f"{budget:.4f}"]


def summarise(text: str, budget: float, folder: pathlib.Path) -> tuple:
    """(summary, tokens, why) from one claude -p call; tokens are what the call reports it used (also on failure)."""
    values = settings.load()
    try:
        done = subprocess.run(command(budget), input=message(text).encode("utf-8"), capture_output=True,
                              timeout=_values()["timeout_seconds"], cwd=str(folder), env=login_folder.run_env())
    except subprocess.TimeoutExpired:
        return "", 0, f"the summary call passed {_values()['timeout_seconds']} seconds"
    except OSError as error:
        return "", 0, f"the summary call did not start ({error.__class__.__name__})"
    said = done.stdout.decode("utf-8", errors="replace")
    try:
        result = json.loads(said)
    except ValueError:
        if login_folder.not_logged_in(said + done.stderr.decode("utf-8", errors="replace")):
            return "", 0, f"the summary call was not logged in (run /login in {login_folder.short()})"
        return "", 0, f"the summary call failed (exit {done.returncode})"
    usage = result.get("usage") if isinstance(result, dict) else None
    tokens = runlog.weighed({"call": usage}, values["token_count"]["cache_read_weight"]) if isinstance(
        usage, dict) else 0
    words = " ".join(str(result.get("result") or "").split()) if isinstance(result, dict) else ""
    if not isinstance(result, dict) or result.get("is_error") or result.get("subtype") != "success" or not words:
        return "", tokens, f"the summary call failed ({result.get('subtype') if isinstance(result, dict) else 'no result'})"
    most = _values()["summary_words"] * 2  # a runaway answer is cut, so the message plan's input stays small
    return " ".join(words.split()[:most]), tokens, ""


def _slug(number: int, link: str) -> str:
    words = re.sub(r"[^a-z0-9]+", "-", urllib.parse.urlsplit(link).path.lower() + urllib.parse.urlsplit(link).query
                   .lower()).strip("-")[-40:] or "video"
    return f"video-{number}-{words}"


def place(item: dict) -> str:
    """The pick's own place: its category, the words the ranking gave it (no place is named in code)."""
    return str(item.get("category", "")).strip().lower()


def choose(found: list, most: int, per_place: int) -> list:
    """Which of the video and podcast picks (at, item, media), best first, get a summary: the best of each place first
    (places in the order of their best pick), then the rest by rank; at most per_place in one place, at most most in all."""
    taken, count = [], {}
    for first in (True, False):
        for one in found:
            kind = place(one[1])
            if one in taken or len(taken) >= most or count.get(kind, 0) >= per_place:
                continue
            if first and kind in count:
                continue
            taken.append(one)
            count[kind] = count.get(kind, 0) + 1
    return taken


def add(picks: list, folder: pathlib.Path, spent, ceiling: int, log) -> tuple:
    """(picks, skipped): the picks, the best videos among them with "summary" and "transcript" when they got them,
    and a Skipped line for each that did not. spent() is the run's tokens so far (None when unreadable); log(line)
    writes to the run log."""
    done_file = folder / DONE
    try:
        earlier = json.loads(done_file.read_text(encoding="utf-8"))
        if isinstance(earlier, dict) and isinstance(earlier.get("picks"), list):
            return earlier["picks"], earlier.get("skipped", [])
    except (OSError, ValueError):
        pass
    values, auto = _values(), settings.load()["automations"]
    sources = folder / "sources"
    sources.mkdir(parents=True, exist_ok=True)
    chosen = [(at, item, media(str(item.get("link", "")), sources)) for at, item in enumerate(picks, 1)]
    chosen = choose([one for one in chosen if one[2]], values["videos_per_run"], values["summaries_per_place"])
    out, skipped, speech_left = [dict(item) for item in picks], [], values["speech_per_run"]
    for at, item, found in chosen:
        stem = _slug(at, found[1])
        target = sources / f"{stem}.md"
        why, used = transcript(found, target, speech_left)
        speech_left -= int(used)
        if why or not target.is_file():
            skipped.append(f"no summary of pick {at} ({why or 'no transcript'})")
            target.unlink(missing_ok=True)
            continue
        cut(target, values["transcript_chars"])
        out[at - 1]["transcript"] = target.as_posix()
        so_far = spent()
        if so_far is None or so_far >= ceiling:
            skipped.append(f"no summary of pick {at} (" + ("the run's tokens cannot be counted" if so_far is None
                                                            else "the run's token ceiling is reached") + ")")
            continue
        budget = min(values["summary_usd"], (ceiling - so_far) / 1_000_000 * auto["usd_per_million"])
        summary, tokens, why = summarise(target.read_text(encoding="utf-8", errors="replace"), budget, folder)
        log(f"- tokens summary {tokens} pick {at}{f' ({why})' if why else ''}")
        if why:
            skipped.append(f"no summary of pick {at} ({why})")
            continue
        (sources / f"{stem}.summary.md").write_text(f"# Summary of pick {at}\n\nLink: {item.get('link', '')}\n\n"
                                                     f"{summary}\n", encoding="utf-8", newline="\n")
        out[at - 1]["summary"] = summary
    done_file.write_text(json.dumps({"picks": out, "skipped": skipped}, ensure_ascii=False, indent=1) + "\n",
                         encoding="utf-8", newline="\n")
    return out, skipped
