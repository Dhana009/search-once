# setup/

`SKILL.md` is `/search-once:setup`: it reports whether search-once's own tools are installed (not installed,
installing with its step, ready, or failed with the reason), installs them now, or says what the computer is missing
(on Windows, Git for Windows, which it offers to install with winget), and helps set up BrowserOS neo, the
logged-in browser for pages behind a login. It is not only for the first time: run it whenever something is missing.
It reads the state that `scripts/hook.sh` writes to `${CLAUDE_PLUGIN_DATA}/install.state`.
