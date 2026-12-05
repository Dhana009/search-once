---
name: setup
description: Shows whether search-once's own tools are installed, installs them now, or says exactly what the computer is missing and offers to install it. Use when the person types /search-once:setup, asks whether search-once is installed or ready, asks to set up, install, check or fix search-once, or when a search-once line says its tools are installing, missing or failed.
---

# Setup: is search-once ready?

search-once installs its own tools (uv, Python 3.12, Scrapling, pdfplumber, Agent Reach, yt-dlp) into its data folder
at the first session after it is installed or updated. This skill shows where that stands and fixes what it can. Tell
the person each result in plain words, one short line each; never only "restart".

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
