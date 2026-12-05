---
name: setup
description: Shows whether search-once's own tools are installed, installs them now, says exactly what the computer is missing and offers to install it, and helps set up BrowserOS neo, the logged-in browser. Use when the person types /search-once:setup, asks whether search-once is installed or ready, asks to set up, install, check or fix search-once or its browser, or when a search-once line says its tools are installing, missing or failed, or a page needs a login or a browser.
---

# Setup: is search-once ready?

search-once installs its own tools (uv, Python 3.12, Scrapling, pdfplumber, Agent Reach, yt-dlp, faster-whisper) into its data folder
at the first session after it is installed or updated. Optional, and only on the person's yes: Obscura (step 4),
BrowserOS neo (step 5), Apify (step 6) and the speech model (step 7). This skill shows where that stands and fixes what it can, at any time, not only the first: run it whenever
something is missing or a search-once line points here. Tell the person each result in plain words, one short line
each; never only "restart".

## 1. Find the shell

- **macOS, Linux, or Windows with Git Bash** (the Bash tool works): go to step 2.
- **Windows without Git Bash** (there is no Bash tool, only PowerShell; or `bash` is not found): search-once's install
  runs in Git Bash, which comes with Git for Windows. Check with PowerShell: `Get-Command git -ErrorAction SilentlyContinue`.
  - If Git is missing, tell the person in one line, then ask whether to install it now. On yes, run in PowerShell:
    `winget install --id Git.Git -e --source winget --accept-package-agreements --accept-source-agreements`.
    If `winget` is not there, give the link https://git-scm.com/download/win (all default options are fine).
  - Then tell them: close Claude Code fully and open it again (it finds Git Bash only when it starts), and type
    `/search-once:setup` once more. Stop here.

## 2. Report

Run, exactly (both paths in double quotes; they can hold spaces):

`CLAUDE_PLUGIN_ROOT="${CLAUDE_PLUGIN_ROOT}" CLAUDE_PLUGIN_DATA="${CLAUDE_PLUGIN_DATA}" sh "${CLAUDE_PLUGIN_ROOT}/scripts/hook.sh" report`

It prints one of:

| First word | What to tell the person | What to do next |
|---|---|---|
| `ready:` | ready, with the tools listed | nothing |
| `installing:` | which step of 3 it is on and for how long; usually 1 to 3 minutes in all | wait about 30 seconds, run the report again, until it says ready or failed |
| `not installed yet:` | it has not started | step 3 |
| `failed:` | the step that failed and the log's last lines, in plain words | step 3 once; if it fails again, give them the log path it printed |

## 3. Install now

Run, exactly:

`CLAUDE_PLUGIN_ROOT="${CLAUDE_PLUGIN_ROOT}" CLAUDE_PLUGIN_DATA="${CLAUDE_PLUGIN_DATA}" sh "${CLAUDE_PLUGIN_ROOT}/scripts/hook.sh" setup`

It installs in the foreground (1 to 3 minutes), printing each step, then the report. Common causes when it fails: no
internet, or a firewall blocking github.com or pypi.org (the downloads come from there); say which.

## 4. The optional browser for pages drawn by their own code (Obscura)

Some pages appear only after the site runs its own code; the usual reader gets nothing from them, and search-once says
so ("Obscura ... is not installed (optional)"). Obscura can read them: a browser with no window and no logins, free and
open source (Apache-2.0), made by an outside developer (github.com/h4ckf0r0day/obscura, about 39,000 stars), about 140 MB.
search-once installs a fixed, tested release and checks its sha256. The checksum proves the file is the tested one; it
does not vouch for the author.

- **Check:** `CLAUDE_PLUGIN_ROOT="${CLAUDE_PLUGIN_ROOT}" CLAUDE_PLUGIN_DATA="${CLAUDE_PLUGIN_DATA}" sh "${CLAUDE_PLUGIN_ROOT}/scripts/hook.sh" obscura status`
- **If not installed:** tell the person, in plain words, what it is and the facts above, then ask: "Do you want
  search-once to install Obscura for pages like these? You can remove it any time." Install only on a clear yes, with
  the same command and `obscura install` in place of `obscura status`, and tell them the line it prints.
- **To remove it** when they ask: the same command with `obscura remove`.
- Never install it without asking, and never ask again in the same session after a no.

## 5. The logged-in browser (BrowserOS neo)

Some pages show their content only to a signed-in person (a post on X, a LinkedIn page). search-once reads those
through BrowserOS neo, a browser for agents that stays signed into the person's accounts and that Claude drives through
its MCP tools (named `mcp__browseros-neo__…`). It is optional: everything else works without it.

- **Check:** are tools named `mcp__browseros-neo__…` available to you? If yes, say "BrowserOS neo: connected". If the
  person's Browser switch (plugboard's Home, or `/config`) is Obscura, add that pages needing a login are skipped
  until they set Browser to BrowserOS neo.
- **If not connected** and the person wants it (ask once, plainly: "Some pages need you to be signed in. Do you want
  search-once to read those through a logged-in browser?"): guide them, one step at a time, waiting for each:
  1. Download BrowserOS neo from https://browseros.com/agents and install it like any browser (free; macOS, Windows
     and Linux).
  2. Open it and sign in to the sites they want research to read (X, LinkedIn, …).
  3. In BrowserOS neo, open a new tab and click **MCP** in the sidebar; next to **Claude Code**, click **Connect**. It
     adds a `browseros-neo` entry to Claude Code's MCP settings, pointing at the local address shown at the top
     (like `http://127.0.0.1:9200/mcp`; nothing leaves the computer). Without the button:
     `claude mcp add --transport http browseros-neo <that address> --scope user`.
  4. Restart Claude Code, run `/search-once:setup` again to see "connected", and set Browser to BrowserOS neo on
     plugboard's Home or in `/config`.
  (BrowserOS docs, read 2026-12-05: docs.browseros.com/neo/how-it-works and /neo/mcp.)
- Never type a password or a key for the person; they sign in themselves in BrowserOS.
- Automations: a run with nobody watching uses neo only for sources its brief pins to `neo`, read only, and only
  those sites; neo must be open (signed in) at the run's time, else those sources are skipped and named.

## 6. Apify, for sources no free reader reaches (optional)

An automation reads LinkedIn, X searches or Reddit at volume through Apify only when no free way works. Apify is a
paid service with a free monthly allowance; search-once caps each run at $0.10 and the month at $4 (settings
`apify.run_cap_usd`, `apify.monthly_cap_usd`) and logs every run's real cost in `apify-spend.jsonl` in the
automations folder.

- **Check:** `"<python>" "${CLAUDE_PLUGIN_ROOT}/scripts/apify.py" status` (never prints the key).
- **If the key is missing** and the person wants Apify: they make an account at apify.com, copy their API token
  (Settings, API and integrations), and put it alone on one line in `~/.config/search-once/apify-key.txt` (the same
  path under their home folder on Windows). They write the file themselves; never ask them to paste the key into the
  chat, and never put it in plugin options, home.json or a settings file. On Mac and Linux: `chmod 600` it.

## 7. The speech model, for videos with no captions (optional)

A video with no captions is read by turning its speech into text on this computer (faster-whisper, free and open
source, MIT licence). The program comes with search-once's tools; its model (`small`, about 0.5 GB, from
huggingface.co/Systran) downloads once into the plugin's data folder. English only; at most 20 minutes of a video and
60 minutes in a run. Without it, videos with no captions are skipped and the briefing or the research says so.

- **Check:** `"<python>" "${CLAUDE_PLUGIN_ROOT}/scripts/speech.py" model status`
- **If not installed:** tell the person, in plain words, what it is and the facts above, then ask: "Do you want
  search-once to download the speech model (about 0.5 GB) so videos without captions can be read? You can remove it
  any time." Install only on a clear yes, with `model install` in place of `model status` (a minute or two), and
  tell them the line it prints.
- **To remove it** when they ask: `model remove`.
- Never download it without asking, and never ask again in the same session after a no.
