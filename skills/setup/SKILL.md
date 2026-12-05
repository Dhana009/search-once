---
name: setup
description: Shows whether search-once's own tools are installed, installs them now, says exactly what the computer is missing and offers to install it, and helps set up BrowserOS neo, the logged-in browser. Use when the person types /search-once:setup, asks whether search-once is installed or ready, asks to set up, install, check or fix search-once or its browser, or when a search-once line says its tools are installing, missing or failed, or a page needs a login or a browser.
---

# Setup: is search-once ready?

search-once installs its own tools (uv, Python 3.12, Scrapling, pdfplumber, Agent Reach, yt-dlp, and Obscura, the
browser for a page the usual reader cannot read) into its data folder at the first session after it is installed or
updated. This skill shows where that stands and fixes what it can, at any time, not only the first: run it whenever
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
| `installing:` | which step of 4 it is on and for how long; usually 1 to 3 minutes in all | wait about 30 seconds, run the report again, until it says ready or failed |
| `not installed yet:` | it has not started | step 3 |
| `failed:` | the step that failed and the log's last lines, in plain words | step 3 once; if it fails again, give them the log path it printed |

## 3. Install now

Run, exactly:

`CLAUDE_PLUGIN_ROOT="${CLAUDE_PLUGIN_ROOT}" CLAUDE_PLUGIN_DATA="${CLAUDE_PLUGIN_DATA}" sh "${CLAUDE_PLUGIN_ROOT}/scripts/hook.sh" setup`

It installs in the foreground (1 to 3 minutes), printing each step, then the report. Common causes when it fails: no
internet, or a firewall blocking github.com or pypi.org (the downloads come from there); say which.

## 4. The logged-in browser (BrowserOS neo)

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
