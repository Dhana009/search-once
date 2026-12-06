# search-once

Search once, keep it. A Claude Code plugin (its skill is `search-once:research`) that researches for you the same, careful way every time, whether you ask once or a timer starts
it. It saves every source before reading it, writes one note per fact with the exact words and where they are, and ends
each research with a front door (`index.md`) and a report whose every number leads back to its source sentence.

**It is a tool, not knowledge.** It ships no research. Everything it finds is saved on your own machine, in the folder
your settings name (`research/` by default, inside the folder you start the run from; never inside the plugin). Where you keep or share your research is up to you.

**Four sizes.** Ultra-light is Claude alone, as it normally searches: a few pages, an answer with links, about 5
minutes, and a short file kept in the research folder. Light (5 sources, the default), medium (10) and deep (30, two
rounds) are full runs with saved sources and checked notes; before one starts, Claude says how long it takes (10 to
15 minutes, 25 to 30, an hour or more) and what it may cost, and asks (twice for medium and deep). Each run then works in its own fresh session in the
background, one reader per source, so you keep working in your chat and the run does not pay to re-read it.

**Free tools, not free to run.** It uses free tools on your machine, but a run spends your Claude usage: up to 1.2M (light),
3M (medium) or 5M (deep) tokens per run and 6M a day for the runs under one research folder (runs started from different folders each get their own day), set in your settings. The caps count
everything a run uses, Claude's own searching and reading and every helper's, from Claude Code's own records of the
session (cached re-reads count a tenth, as they cost a tenth); a run whose records cannot be read stops. A run in its own session (`run.py`: every run started by a timer, and every full run you approve unless you choose "run it here") also has a hard dollar stop
that counts everything, the coordinator included: $3.60 light, $9 medium, $15 deep (`timer.max_budget_usd`), and it
stops at 180 minutes. Budget with that in mind. Reading pages through your logged-in browser and paid services are off until you turn them on.

## Install

In Claude Code:

```
/plugin marketplace add Dhana009/search-once
/plugin install search-once@search-once
```

Then start a new session: the plugin installs its tools in the background (1 to 3 minutes, once), says so in one line,
and says again when they are ready. Type `/search-once:setup` at any time to see how far it is, install it now, or
find out what your computer is missing (on Windows it offers to install Git for Windows). Ask for research in
your own words, for example "research how people turn web pages into clean Markdown, light depth".

## What it needs

Nothing to install by hand: Claude Code, and `curl` and `tar` (every Mac, almost every Linux and Windows 10 or newer
have them). **On Windows, also Git for Windows** (free, https://git-scm.com/download/win): Claude Code runs plugin hooks
and its Bash tool in the Git Bash it brings; without it they run in PowerShell, where this plugin cannot install itself.
Tested on clean Windows, macOS and Linux machines (`.github/workflows/fresh-install.yml`). The
plugin installs everything else itself, the way Claude Code's plugin docs describe: at the first session after you
install or update it, a hook installs its tools in the background (1 to 3 minutes, once), into the plugin's own data folder
(`~/.claude/plugins/data/…`). Nothing goes into system folders, nothing asks for a password, and uninstalling the
plugin deletes that folder. Until the install is done, the session shows one line saying so.

| What | What it is for |
|---|---|
| uv 0.13.13 | installs the rest (its download is checked by its sha256) |
| Python 3.12 | runs the plugin's scripts; uv's own copy, so a Mac needs no Command Line Tools |
| Scrapling 0.5.2 | turns a web page into clean text before it is saved |
| pdfplumber 0.11.11 | turns a PDF into text twice: sentences, and tables |
| Agent Reach 1.6.1 | reads GitHub repositories and YouTube captions |
| yt-dlp 2026.8.19 | YouTube captions when Agent Reach is blocked (the version Agent Reach needs) |
| Obscura v0.2.8 (optional) | a browser with no window and no logins, for a page the usual reader cannot read (one that appears only after its own code runs); installed only when you say yes in `/search-once:setup`, and removable there; checked by its sha256 ([Obscura](https://github.com/h4ckf0r0day/obscura), Apache-2.0, by an outside developer) |

Every package and every one of their dependencies (62 in all) is fixed in `deps/requirements.lock` at an exact
version with its sha256, and installed with `--require-hashes`: a file that does not match is refused. The install
takes about 600 MB, and about 140 MB more if you add Obscura. `"<python>" "<plugin>/scripts/setup.py" check` says whether everything is
there, and where the install log is.

Claude Code gives the rest: web search, the helper, checker and writer agents (Sonnet, medium effort), and the plugin's
hooks. It searches only free public sources: web search, arXiv, OpenAlex, Open Library, GitHub, YouTube. Most pages are
read the usual way; a page drawn by its own code needs a browser, Obscura, which `/search-once:setup` offers to
install (only on your yes). A page behind a login (a post on X, a LinkedIn
page) needs BrowserOS neo, your own logged-in browser for agents: off until you set Browser to it, and
`/search-once:setup` helps you set it up. Paid services are off until you turn them on in your own settings.

**What it keeps, and where:** saved copies of everything it reads, one checked note per fact, the report, its front
door and a run log, all in the folder your settings name, on your machine. The plugin itself holds no research and
nothing about anyone.

## Start here

You do not need to read anything else to begin an automation (a briefing on a schedule):

1. Install search-once (above) and type `/search-once:setup`. It installs what the plugin needs and says what your computer lacks.
2. Say what you want to stay on top of, in your own words ("keep me current on AI lab news, morning and evening"). Claude asks seven short questions, one at a time, each with a suggestion: your goal, what counts and what to skip, where to look, when, how many items, how big a run may be, and where it should reach you. It ends with a summary you approve.
3. Claude writes the brief, checks that each source can be read, runs one trial and shows you the briefing. Nothing runs on its own yet.
4. Say yes and it is switched on, with one entry in your computer's own scheduler. You can pause, change or remove it at any time by asking.
5. For your phone (optional): create a Telegram bot with @BotFather, put its token in the one file `~/.claude/plugboard/relay/bots.env` (`@your_bot=<token>`), and type `/relay inbox search-once`. Each briefing then arrives as a short header and one message per item, with its summary and link; a reply to an item is saved with that item for you to talk about later. How the messages are made is yours to say in plain words in the brief's "Message plan" (for example "one message for all Anthropic and OpenAI items, best first; every other item its own message"), with four example plans to start from (items, digest, headlines, cards); a plan may ask for bold on titles and labels; the run packs the picks by it, code checks every pick is sent once with its own link, and if that fails you get one message per item and the briefing says why.
6. Videos and podcasts (0.8.0): the best video and podcast pick of each place (the pick's category; up to 5 in all, both settings) comes with a summary of about 150 words of what is said, made from their captions, else from their sound turned into text on your computer (at most 2 a run, never over 60 minutes), by a small model whose tokens count in the run's own limit. A podcast is a source by its RSS feed link. To keep a copy of every run in a folder of yours ("save each run to ~/Documents/briefings"), say so: the brief's "Copy to" part gets that folder, and each real run copies its briefing, sources, transcripts and summaries to `<folder>/<automation>/<date-time>/`.

## Automations

An automation is an agent on a schedule, on your own computer with your own Claude login: at the times you set, it
looks across the places you name and brings back only the few things that matter to you, ranked by your own weights,
as a short *personal briefing* in the research folder (`<research folder>/<topic>/quick/`). Ask Claude to set one up
("a daily AI briefing at 10:00 and 18:00"): it writes the brief with you, checks each source once, runs a trial, and
switches it on only after you approve the trial. Everything it found that did not make the cut is kept under "Also
seen". It never sends an item twice, never passes its own token ceiling (300k for ultra-light, with a dollar stop)
or the daily cap, and reads only the sites its brief names. You name a source, not a tool: each is read the cheapest
way that works (a plain read, Obscura if you installed it, your signed-in BrowserOS neo only for sources you pin to it,
read only and only those sites, then Apify with your own key, each run capped at $0.10 and the month at $4). One entry in your system's own
scheduler (launchd on a Mac, Task Scheduler on Windows, a systemd timer or cron on Linux) checks every 30 minutes and
at login what is due; a time missed while the computer was off runs once when it is back. The scheduler entry is
installed only on your yes. Each briefing is sent through plugboard's hub, which plugboard's relay can carry
to your phone (a header, then one message per item by default). Automations live in `search-once/automations` in your home folder (setting `automations.folder`), so
they outlive the plugin. A video with no captions is read by turning its speech into text on your computer (English
only), once you say yes to the speech model in `/search-once:setup`.

## With plugboard

search-once works on its own. With [plugboard](https://github.com/Dhana009/plugboard) installed (`/hub`):

- **Home** shows its three switches: **Depth** (ultra-light, light, medium, deep), **Daily token cap** (in millions) and **Browser**
  (Obscura or BrowserOS neo, for a page that needs a browser). They are also in `/config`. A value in your own
  settings file wins over the switch.
- Its **search-once** tab shows, in a few short lines: whether its tools are ready (or which install step, or why it
  failed), today's tokens against the cap and the number of runs, the latest run, and your recent research topics.
- When its background install ends, you get one notice through plugboard (on your phone too, when you are away).

## Settings

Defaults are in `settings/research.json`. To change one, put only that value in your own file,
`~/.config/search-once/settings.json` (or the path in `SEARCH_ONCE_SETTINGS`), for example:

```json
{"research_root": "notes/research", "default_depth": "light"}
```

Never put a key in a settings file. The one paid service, Apify, reads its key from one file,
`~/.config/search-once/apify-key.txt` (the key alone on one line), and the plugin stops if a settings value looks like
a key.

## Folders

| Folder | What lives there |
|---|---|
| `.claude-plugin/` | the plugin's name and version |
| `settings/` | the default settings |
| `scripts/` | the commands the research run uses, and the hook that installs the tools |
| `deps/` | what the plugin installs for itself: the lock file with every version and sha256, the uv release, and the Obscura release |
| `skills/` | the research skill (the run, step by step) and the automations skill (setting one up, its brief) |
| `agents/` | the three workers: `research-helper` (fact notes, no web tools), `research-checker` (claim check and audit), `research-writer` (report and front door) |
| `hooks/` | the background install of the tools, the session line while they are not ready, the search proof written after every real search, the guard that keeps the workers' writes inside the research folder, and the plugboard tab |
| `types/` | plugboard's hub contract, for the plugboard tab |
| `tests/` | one test file per script, and the plugboard tab's tests |

Status: 0.8.2 (automations: the short command /search-once:talk starts the talk about one that runs; summaries go to the best video or podcast of each place, not only the top ranked ones; the number a person sees in a phone message restarts at 1 in every message, checked in code; the best video and podcast picks of a run get a short summary from their transcript (captions, else local speech to text), shown in the briefing and used by the phone messages; podcasts read by their RSS feed; each real run can leave a copy of its briefing, sources and summaries in a folder you choose; the phone messages may carry **bold** on titles and labels, the one mark allowed (plugboard's relay 0.6.0 shows it as real bold; a "cards" example plan with bold labels); a read that comes back empty counts as failed and the next way is tried; YouTube channels read by their feed, YouTube searches listed by this week's uploads, subreddits by their feed else BrowserOS neo; neo pages read by code before the run, the signed-in account checked once, any it cannot read named in Skipped; the phone messages made by your own Message plan in plain words, checked in code; talk about one that runs with search-once:automation-feedback, which also reads your phone replies when plugboard's relay carries them, and the change the person agrees applies at once; each source read the cheapest way that works, signed-in sites read only through BrowserOS neo or Apify with its spending capped, videos with no captions read by local speech to text; being piloted). Proven on real research runs; installs from nothing on clean Windows, macOS and Linux machines. MIT licence.
