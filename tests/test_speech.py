"""Tests for scripts/speech.py and the video path that uses it (save.py, route.py).

faster-whisper and yt-dlp are replaced by stand-ins, so no test downloads a model or a video (the CI transcribes a real
clip with the tiny model instead). Each test names the harm it guards.
"""

import json
import os
import pathlib
import sys
import tempfile
import types
import unittest
import unittest.mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import save  # noqa: E402
import settings  # noqa: E402
import speech  # noqa: E402

LINK = "https://www.youtube.com/watch?v=abc"


class FakeModel:
    """faster-whisper's WhisperModel: says the language it was given and keeps the clip it was asked for."""
    language = "en"
    clips = []

    def __init__(self, *_, **__):
        pass

    def transcribe(self, audio, language=None, clip_timestamps="0", beam_size=5):
        FakeModel.clips.append(clip_timestamps)
        return iter([types.SimpleNamespace(text=" spoken words ")]), types.SimpleNamespace(language=FakeModel.language)


class SpeechTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.here = pathlib.Path(self.tmp.name)
        os.environ["CLAUDE_PLUGIN_DATA"] = str(self.here / "data")
        own = self.here / "own.json"
        own.write_text(json.dumps({"research_root": str(self.here / "research")}), encoding="utf-8")
        os.environ[settings.USER_ENV] = str(own)
        FakeModel.language, FakeModel.clips = "en", []
        sys.modules["faster_whisper"] = types.SimpleNamespace(WhisperModel=FakeModel)
        self.downloads = []

    def tearDown(self):
        sys.modules.pop("faster_whisper", None)
        os.environ.pop("CLAUDE_PLUGIN_DATA", None)
        os.environ.pop(settings.USER_ENV, None)
        self.tmp.cleanup()

    def with_model(self):
        folder = speech.model_folder()
        folder.mkdir(parents=True)
        (folder / "model.bin").write_bytes(b"x")

    def fake_yt(self, duration="600"):
        """yt-dlp: prints the duration and title, and 'downloads' the sound."""
        def run(command, **_):
            if "--print" in command:
                return types.SimpleNamespace(stdout=f"{duration}|Chan | Title\n".encode(), returncode=0)
            self.downloads.append(command)
            out = pathlib.Path(command[command.index("-o") + 1].replace("%(ext)s", "m4a"))
            out.write_bytes(b"sound")
            return types.SimpleNamespace(stdout=b"", returncode=0)
        return run

    def video(self, ledger=None, duration="600"):
        target = self.here / "v.md"
        with unittest.mock.patch.object(speech, "own_tool", return_value=pathlib.Path("yt-dlp")), \
                unittest.mock.patch.object(speech.subprocess, "run", side_effect=self.fake_yt(duration)):
            return speech.video_text(LINK, target, ledger), target

    def test_without_the_model_a_video_is_skipped_and_says_how(self):
        # Guards: a 0.5 GB download started by itself, or a no-caption video dropped with no word of why.
        why, _ = self.video()
        self.assertIn("speech model is not installed", why)
        self.assertIn("/search-once:setup", why)
        self.assertEqual(self.downloads, [])

    def test_english_speech_becomes_the_sources_text(self):
        # Guards: a video with no captions lost to the briefing although its speech could be read.
        self.with_model()
        why, target = self.video()
        self.assertEqual(why, "")
        text = target.read_text(encoding="utf-8")
        self.assertIn("spoken words", text)
        self.assertIn("Link: " + LINK, text)

    def test_another_language_is_skipped_with_a_line(self):
        # Guards: a French video read as English nonsense into a briefing (decision 11: English only).
        self.with_model()
        FakeModel.language = "fr"
        why, target = self.video()
        self.assertIn("another language (fr)", why)
        self.assertFalse(target.exists())

    def test_the_bounds_per_video_and_per_run(self):
        # Guards: a two-hour podcast or a run of many videos keeping the computer busy for an hour or more.
        self.with_model()
        ledger = self.here / "run" / speech.LEDGER
        self.video(ledger, duration="7200")
        self.assertEqual(FakeModel.clips[-1], "0,1200")  # 20 minutes of a 2-hour video
        self.assertIn("the first 20 minutes", (self.here / "v.md").read_text(encoding="utf-8"))
        self.video(ledger, duration="7200")
        self.video(ledger, duration="7200")  # 60 minutes used
        why, _ = self.video(ledger, duration="60")
        self.assertIn("minutes of speech are used up", why)
        self.assertEqual(len(self.downloads), 3)

    def test_never_the_systems_yt_dlp(self):
        # Guards: the system's own yt-dlp (stale on this Mac, it failed) used when the plugin's is missing.
        with unittest.mock.patch.object(speech.sys, "executable", str(self.here / "nowhere" / "python")):
            self.assertIsNone(speech.own_tool("yt-dlp"))
        self.with_model()
        with unittest.mock.patch.object(speech, "own_tool", return_value=None):
            self.assertIn("own yt-dlp is missing", speech.video_text(LINK, self.here / "v.md"))

    def test_save_says_why_a_video_was_not_saved(self):
        # Guards: "the fetch failed" for a video whose real reason (no model, other language) the person can fix.
        def no_captions(command, **_):
            return types.SimpleNamespace(stdout=b"{}", returncode=0)
        with unittest.mock.patch.object(save.subprocess, "run", side_effect=no_captions), \
                unittest.mock.patch.object(save, "redirects_public", return_value=True), \
                unittest.mock.patch.object(save.speech, "own_tool", return_value=pathlib.Path("yt-dlp")):
            code, line = save.save("t", LINK, "video", "v", today=None)
        self.assertEqual(code, 1)
        self.assertIn("speech model is not installed", line)

    def test_an_automation_reads_a_video_by_its_speech_not_its_page(self):
        # Guards: a YouTube video source read as its web page (menus, no words of the video), with the run's minutes
        # not counted.
        target = self.here / "run" / "sources" / "01-v.md"
        target.parent.mkdir(parents=True)
        import route  # noqa: PLC0415
        with unittest.mock.patch.object(route.save, "fetch_video", return_value=False) as video, \
                unittest.mock.patch.object(route.save, "fetch_web") as web, \
                unittest.mock.patch.object(route.save, "address_problem", return_value=""):
            route.save.NOTE = ""
            why = route._plain(LINK, target)
        web.assert_not_called()
        self.assertEqual(video.call_args[0][2], self.here / "run" / speech.LEDGER)
        self.assertEqual(why, "no captions could be read")


if __name__ == "__main__":
    unittest.main()
