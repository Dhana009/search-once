"""Tests for scripts/setup.py and scripts/hook.sh: the tools search-once installs for itself.

Each test names the harm it guards against. Nothing real is installed: hook.sh gets a stand-in uv (or curl).
"""

import contextlib
import io
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import settings  # noqa: E402
import setup  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
HOOK = ROOT / "scripts" / "hook.sh"
FAKE_UV = """#!/bin/sh
# Stands in for uv: "venv ... <path>" makes <path>/bin/python; "pip install" records its arguments.
echo "$@" >> "$(dirname "$0")/uv-calls"
if [ "$1" = venv ]; then
  for last; do :; done
  mkdir -p "$last/bin" && ln -sf "%s" "$last/bin/python"
fi
exit 0
""" % sys.executable


class SetupTest(unittest.TestCase):
    """The plugin's data folder empty, installing, installed, and changed."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.data = pathlib.Path(self.folder.name) / "data"
        self.bin = pathlib.Path(self.folder.name) / "bin"
        self.bin.mkdir()
        self.version = re.search(r"^version (\S+)", (ROOT / "deps" / "uv.txt").read_text(), re.M).group(1)
        self.obscura = re.search(r"^version (\S+)", (ROOT / "deps" / "obscura.txt").read_text(), re.M).group(1)

    def tearDown(self):
        self.folder.cleanup()

    def hook(self, *args, path=None, extra=None):
        env = {"PATH": path or os.environ.get("PATH", ""), "HOME": self.folder.name,
               "CLAUDE_PLUGIN_ROOT": str(ROOT), "CLAUDE_PLUGIN_DATA": str(self.data), **(extra or {})}
        return subprocess.run([shutil.which("sh") or "/bin/sh", str(HOOK), *args], capture_output=True, text=True,
                              encoding="utf-8", env=env, input="{}", timeout=60)

    def fake_uv(self):
        (self.data / "bin").mkdir(parents=True)
        (self.data / ".search-once").touch()  # the plugin's own data folder, as an earlier install marks it
        (self.data / "bin" / "uv").write_text(FAKE_UV)
        (self.data / "bin" / "uv").chmod(0o755)
        (self.data / "bin" / "uv.version").write_text(self.version + "\n")

    def test_a_new_install_says_the_tools_are_coming_and_no_hook_fails(self):
        # Guards: "python3: not found" at every session start and after every search on a machine with no Python.
        status = self.hook("status")
        self.assertEqual(status.returncode, 0)
        self.assertIn("install in the background", status.stdout)
        proof = self.hook("run", "search_proof.py")
        self.assertEqual((proof.returncode, proof.stdout, proof.stderr), (0, "", ""))

    @unittest.skipIf(os.name == "nt", "a stand-in uv cannot be a .exe; the real install is checked on Windows in CI")
    def test_the_install_puts_the_locked_packages_in_the_data_folder(self):
        # Guards: tools landing in system folders, unpinned, or with no hash check.
        self.fake_uv()
        self.assertEqual(self.hook("install").returncode, 0)
        self.assertIn("done", (self.data / "install.log").read_text())
        calls = (self.data / "bin" / "uv-calls").read_text()
        self.assertIn(f"venv --quiet --clear --python 3.12 {self.data / 'venv'}", calls)
        self.assertIn(f"--require-hashes -r {ROOT / 'deps' / 'requirements.lock'}", calls)
        self.assertIn("--exclude-newer", calls)  # the build tools of Agent Reach's source archive stay at the tested date
        self.assertEqual((self.data / "requirements.lock").read_bytes(),
                         (ROOT / "deps" / "requirements.lock").read_bytes())
        self.assertEqual(self.hook("status").stdout, "")
        # Once installed, the hook runs the plugin's scripts with the installed Python.
        self.assertIn("· turns a web page", self.hook("run", "setup.py", "check").stdout)

    @unittest.skipIf(os.name == "nt", "a stand-in uv cannot be a .exe; the real install is checked on Windows in CI")
    def test_the_report_says_where_the_install_stands(self):
        # Guards: a person told only "restart", never knowing whether the install is running, done or broken.
        self.assertTrue(self.hook("report").stdout.startswith("not installed yet:"))
        self.data.mkdir(parents=True)
        (self.data / "installing").mkdir()
        (self.data / "install.state").write_text("step 2 1 Python 3.12\n")
        self.assertRegex(self.hook("report").stdout, r"^installing: step 2 of 3, Python 3\.12, for \d+ s so far")
        (self.data / "installing").rmdir()
        self.fake_uv() if not (self.data / "bin").exists() else None
        done = self.hook("install")
        self.assertIn('"systemMessage": "search-once: its tools are installed and ready', done.stdout)
        self.assertTrue(self.hook("report").stdout.startswith("ready: search-once's tools are installed"))

    @unittest.skipIf(os.name == "nt", "a stand-in uv cannot be a .exe; the real install is checked on Windows in CI")
    def test_a_failed_install_says_where_and_tells_the_session(self):
        # Guards: a failed install that nobody hears about.
        (self.bin / "curl").write_text('#!/bin/sh\nexit 22\n')
        (self.bin / "curl").chmod(0o755)
        out = self.hook("install", path=f"{self.bin}:/usr/bin:/bin")
        self.assertIn("installing its tools failed at: uv, the installer", out.stdout)
        report = self.hook("report").stdout
        self.assertTrue(report.startswith("failed: uv, the installer"), report)
        self.assertIn("uv download failed", report)

    @unittest.skipIf(os.name == "nt", "a stand-in uv cannot be a .exe; the real install is checked on Windows in CI")
    def test_a_changed_lock_installs_again_and_an_unchanged_one_does_not(self):
        # Guards: an update never reaching the user, or every session reinstalling.
        self.fake_uv()
        self.hook("install")
        calls = self.data / "bin" / "uv-calls"
        calls.unlink()
        self.hook("install")
        self.assertFalse(calls.exists())
        (self.data / "requirements.lock").write_text("an older lock")
        self.assertIn("install in the background", self.hook("status").stdout)
        self.hook("install")
        self.assertTrue(calls.exists())

    @unittest.skipIf(os.name == "nt", "a stand-in uv cannot be a .exe; the real install is checked on Windows in CI")
    def test_a_uv_download_that_is_not_the_tested_file_is_refused(self):
        # Guards: a changed or harmful uv release landing on a user's machine unchecked.
        (self.bin / "curl").write_text('#!/bin/sh\nwhile [ "$1" != -o ]; do shift; done\necho junk > "$2"\n')
        (self.bin / "curl").chmod(0o755)
        self.hook("install", path=f"{self.bin}:/usr/bin:/bin")
        log = (self.data / "install.log").read_text()
        self.assertIn("refused", log)
        self.assertIn("failed", log)
        self.assertFalse((self.data / "venv").exists())
        self.assertIn("failed", self.hook("status").stdout)

    @unittest.skipIf(os.name == "nt", "a stand-in uv cannot be a .exe; the real install is checked on Windows in CI")
    def test_obscura_is_never_installed_without_the_persons_yes(self):
        # Guards: an outside browser program downloaded onto every machine (DJ: "if they want, they'll install it").
        self.fake_uv()
        (self.bin / "curl").write_text('#!/bin/sh\necho "$@" >> "$(dirname "$0")/curl-calls"\nexit 22\n')
        (self.bin / "curl").chmod(0o755)
        self.assertEqual(self.hook("install", path=f"{self.bin}:/usr/bin:/bin").returncode, 0)
        self.assertFalse((self.bin / "curl-calls").exists())
        self.assertFalse((self.data / "obscura").exists())
        self.assertTrue(self.hook("report").stdout.startswith("ready:"))
        self.assertIn("not installed: Obscura (optional)", self.hook("obscura", "status").stdout)

    @unittest.skipIf(os.name == "nt", "a stand-in uv cannot be a .exe; the real install is checked on Windows in CI")
    def test_an_obscura_download_that_is_not_the_tested_file_is_refused(self):
        # Guards: a changed or harmful browser release landing on a user's machine unchecked, after their yes.
        self.fake_uv()
        self.hook("install")
        (self.bin / "curl").write_text('#!/bin/sh\nwhile [ "$1" != -o ]; do shift; done\necho junk > "$2"\n')
        (self.bin / "curl").chmod(0o755)
        out = self.hook("obscura", "install", path=f"{self.bin}:/usr/bin:/bin")
        self.assertIn("refused: the Obscura download is not the tested file", out.stdout)
        self.assertEqual(out.returncode, 1)
        self.assertFalse((self.data / "obscura" / "obscura").exists())
        self.assertEqual(self.hook("obscura", "remove").returncode, 0)

    def test_the_browser_release_is_fixed_for_every_machine_kind(self):
        # Guards: a Mac, Linux or Windows machine with no checked Obscura to install.
        text = (ROOT / "deps" / "obscura.txt").read_text()
        for target in ("aarch64-macos", "x86_64-macos", "aarch64-linux", "x86_64-linux", "x86_64-windows"):
            self.assertRegex(text, rf"(?m)^{target} [0-9a-f]{{64}}$")

    def test_the_home_switches_are_written_only_into_the_plugins_own_folder(self):
        # Guards: a switch on Home that never reaches the research run, a strange value passed on, or a file dropped
        # into a folder that is not search-once's, which would then refuse to install there.
        options = {"CLAUDE_PLUGIN_OPTION_DEPTH": "light", "CLAUDE_PLUGIN_OPTION_DAILY_TOKEN_CAP": "3",
                   "CLAUDE_PLUGIN_OPTION_BROWSER": "BrowserOS neo"}
        self.data.mkdir(parents=True)
        self.hook("status", extra=options)
        self.assertFalse((self.data / "home.json").exists())
        (self.data / ".search-once").touch()
        self.hook("status", extra=dict(options, CLAUDE_PLUGIN_OPTION_DEPTH="rm -rf"))
        written = __import__("json").loads((self.data / "home.json").read_text())
        self.assertEqual(written, {"depth": "", "daily_token_cap": "3", "browser": "BrowserOS neo"})

    def test_every_package_in_the_lock_has_an_exact_version_and_a_hash(self):
        # Guards: a dependency installed at whatever version its author published last.
        lock = (ROOT / "deps" / "requirements.lock").read_text()
        blocks = [block for block in re.split(r"\n(?=[a-z0-9])", lock) if re.match(r"[a-z0-9]", block)]
        self.assertGreater(len(blocks), 10)
        for block in blocks:
            first = block.splitlines()[0]
            self.assertTrue("==" in first or " @ https://" in first, first)
            self.assertRegex(block, r"--hash=sha256:[0-9a-f]{64}", first)
        self.assertIn("agent-reach @ https://github.com/Panniantong/Agent-Reach/releases/download/v1.6.1/", lock)
        self.assertNotIn("latest", lock)

    def test_the_uv_release_is_fixed_for_every_machine_kind(self):
        # Guards: a Mac or Linux machine with no checked uv to install with.
        text = (ROOT / "deps" / "uv.txt").read_text()
        for target in ("aarch64-apple-darwin", "x86_64-apple-darwin", "x86_64-unknown-linux-gnu",
                       "aarch64-unknown-linux-gnu"):
            self.assertRegex(text, rf"(?m)^{target} [0-9a-f]{{64}}$")

    def test_check_names_what_is_missing(self):
        # Guards: a research run starting before its tools are installed.
        values = {"programs": {"scrapling": "web pages"}, "modules": {"json": "x", "no_such_module_x": "y"},
                  "system": {"sh": "z"}}
        self.assertEqual(setup.missing(values, here=self.bin), ["scrapling", "no_such_module_x"])
        (self.bin / "scrapling").write_text("")
        self.assertEqual(setup.missing(values, here=self.bin), ["no_such_module_x"])


class PdfTextTest(unittest.TestCase):
    """Runs only where pdfplumber is installed (the plugin's own venv)."""

    @unittest.skipUnless(__import__("importlib").util.find_spec("pdfplumber"), "pdfplumber is in the plugin's venv")
    def test_a_pdf_gives_words_with_spaces_and_a_layout_text(self):
        # Guards: words run together ("trainingfor3.5days"), so no quote from a paper could ever match.
        import pdf_text  # noqa: PLC0415
        folder = pathlib.Path(tempfile.mkdtemp())
        pdf = folder / "a.pdf"
        pdf.write_bytes(MINIMAL_PDF)
        self.assertTrue(pdf_text.write_texts(pdf, folder / "a.txt", folder / "a.layout.txt"))
        self.assertIn("training for 3.5 days", (folder / "a.txt").read_text())
        self.assertIn("training for 3.5 days", (folder / "a.layout.txt").read_text())
        shutil.rmtree(folder)


def _minimal_pdf(text: str) -> bytes:
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
               b"/Resources << /Font << /F1 5 0 R >> >> >>",
               b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    return out + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, start)


MINIMAL_PDF = _minimal_pdf("We trained it training for 3.5 days on eight GPUs.")


if __name__ == "__main__":
    unittest.main()
