# deps/

What search-once installs, by Claude Code's documented pattern for plugin dependencies: a SessionStart hook installs
them into the plugin's data folder (`${CLAUDE_PLUGIN_DATA}`, which survives updates and is deleted on uninstall)
whenever `requirements.lock` differs from the copy installed there. Nothing goes into system folders; no sudo.

| File | What it is |
|---|---|
| `requirements.in` | the packages, at their tested versions: Scrapling, pdfplumber, Agent Reach (with the yt-dlp it needs), faster-whisper with av 16.0.1 (speech to text; its model downloads only on the person's yes) |
| `requirements.lock` | every package and every dependency at an exact version with its sha256 (made from `requirements.in`; the command is at its top). Installed with `--require-hashes`, so a file that does not match is refused |
| `obscura.txt` | the Obscura release (the browser for a page that needs one) with its sha256 for each kind of machine, from the release's SHA256SUMS; no build for Windows on ARM |
| `uv.txt` | the uv release that does the install, with its sha256 for each kind of machine, and the Python version uv puts in the venv |

Agent Reach is a source archive built at install; hook.sh passes `--exclude-newer` so its build tools cannot be newer
than the tested date. Move that date with the lock.

To change a version: edit `requirements.in`, make the lock again, run the tests and a fresh-machine install, then
commit both files.
