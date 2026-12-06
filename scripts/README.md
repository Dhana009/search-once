# scripts/

Each runs with the plugin's own Python: `"${CLAUDE_PLUGIN_DATA}/venv/bin/python" "${CLAUDE_PLUGIN_ROOT}/scripts/<script>.py" …` (in the usage lines, `<python>` and `<plugin>`).

| File | Job |
|---|---|
| `settings.py` | reads the defaults and the person's own settings; refuses a value shaped like a key |
| `prepare.py` | the 12 checks of `research-output v2`: `check <topic> <report>` (all, or `--round`), `source <topic> <report> <file>` and `note <topic> <report> <id>…` (checks 1-3, reporting only) |
| `save.py` | `<topic> <link> --kind <paper/web/video/github/book>`: reuses a fresh saved copy or fetches with the free tool for the kind; PDFs as two texts and the PDF; checks the page is real (a web page that is not: Obscura, when Browser is Obscura); writes the index row with fingerprints, licence and Private; refuses bad addresses; logs every fetch |
| `brief.py` | `check <brief.md>`: the brief gate; names every part still missing, or says the brief is complete; a brief with the line `automation v1` is checked as an automation brief |
| `rank.py` | ranks a briefing's candidates in code (design 4b): merge by link, drop seen and Never, score 0 to 10 by the brief's weights, halve by age, pick by relevance minus repetition (MMR) at or above the minimum, at most the count and at most so many per category; the rest is Also seen |
| `briefing.py` | writes the briefing file in `<research_root>/<topic>/quick/`, its line at the top of the topic README's `## Quick`, `seen.json` (links sent) and reads `today.json` (one-day weights or count) |
| `automate.py` | the front door for automations: `add`, `list`, `check`, `run [--trial]`, `on`, `off`, `remove`, `tick`, `schedule install\|remove\|status`; and, for the run and the hub, `finish`, `send`, `tokens`, `notices` |
| `automation_run.py` | one automation run: checks the brief and the daily cap, reads the brief's sources by their routes first (`route.py`), then runs Claude Code headless with the person's login folder, only WebSearch, WebFetch of the brief's web and auto sites and its own two commands, and never a browser; a logged-out run ends stopped with what to do, a dollar stop from its token ceiling; `finish` ranks in code and gives the run its message plan and the numbered picks; `send` checks the messages the run wrote and writes the briefing, seen.json, the log's end and the notices |
| `message_plan.py` | the phone messages by the person's Message plan: the plan in force (their words, else the example plan their Message style names, else the default), the picks the run sees (numbered, no links), the guards on its `messages.json` (every pick once, no link or path of its own, no mark but balanced **bold**, at most so many messages and characters, links only from the picks) and the fixed items messages, no model, when they fail |
| `route.py` | reads each Access source the cheapest way that works (plain read, or the site's own way from `automations.sites`; Obscura if installed; neo in a run that may use it; Apify last; a pinned Way alone); a read with too little real text counts as failed (`page_text.py`), remembers what worked in `routes.json` and retries the cheaper ways weekly; what no way reads goes to the briefing's Skipped with why |
| `apify.py` | `status`, `run <actor> --input <json>`: one named Apify actor with `maxTotalChargeUsd`, the key from `~/.config/search-once/apify-key.txt` (never printed), refused when this month's spend plus the run's cap passes `apify.monthly_cap_usd`; each run's real cost in `apify-spend.jsonl` |
| `speech.py` | `model status\|install\|remove`, `transcribe <audio>`: a video with no captions read by its speech, on this computer (faster-whisper small, int8, CPU; the plugin's own yt-dlp downloads the sound only), English only, at most 20 minutes a video and 60 a run; the model only on the person's yes |
| `neo.py` | BrowserOS neo for an unattended run, read only: its entry in the person's Claude Code MCP settings, whether it answers now, and the sites the guard allows |
| `neo_read.py` | reads a page in BrowserOS neo by code for the route (neo's MCP over HTTP: its own tab, wait, read as Markdown, close), checking the signed-in account once a run per site (`automations.neo.account_by_site`) |
| `page_text.py` | whether a read came back empty: its characters of real text (links' addresses, images and data: URIs dropped) against `automations.min_real_chars` |
| `site_ways.py` | a site's own cheap plain read from `automations.sites`: an RSS or Atom feed as items (a YouTube channel, a subreddit), or a listing by the plugin's yt-dlp (a YouTube search); a Query row named for a site in `automations.query_links` read as that link |
| `neo_guard.py` | PreToolUse hook, a second lock (runs get no browser): in an automation run's environment, only reading tools, only the tab the run opened itself, and only the sites in its brief's Access |
| `login_folder.py` | the person's `CLAUDE_CONFIG_DIR`, recorded at `add` and `schedule install` in the data folder and passed to every headless run (a scheduler gives none); spots "Not logged in" |
| `store.py` | where each automation's files live (`<automations folder>/<name>/`) and its `state.json` |
| `scheduler.py` | the one entry in this system's scheduler that runs `automate.py tick` (launchd agent, Task Scheduler task, systemd user timer, else cron), through a launcher in the plugin's data folder that follows the plugin's current folder |
| `due.py` | when an automation is due: a time passed since its last run (a missed time runs once) and the next time |
| `notice.py` | the hub notices a briefing leaves (`notices.json`), each sent once, with its automation and item link |
| `replies.py` | the person's phone replies to briefing items, from plugboard relay's mailbox when it is there, saved per automation |
| `automation_brief.py` | reads and checks an automation brief ("automation v1"): its parts as values (criteria, Never with end dates, Bring back, When, Size, Access, Topic), and every problem in plain words |
| `runlog.py` | the run log and the cost caps: `start` (refuses an unapproved brief or a full day), `tokens` (counts the run's tokens from Claude Code's records of the session, coordinator and workers; says stop at the ceiling, the reading share or the daily cap, or when the records cannot be read), `note`, `end`, `today` |
| `claims.py` | the claim check and the audit as files for a fresh checker: `input`, `apply`, `audit`, `count` |
| `run.py` | starts a run with no person present (a timer or another program): checks the brief first, then runs Claude Code headless on the coordinator's model with only the allowed tools |
| `neo_save.py` | saves a page read in the logged-in browser  |
| `setup.py` | `check`: whether the tools the plugin installed for itself are there; `install`: the hook's install, now, in `CLAUDE_PLUGIN_DATA` (or the folder above the plugin's own venv, when run with that venv's Python; with any other Python and no `CLAUDE_PLUGIN_DATA` it says so and exits 6); it refuses any folder that is not the plugin's own |
| `search_proof.py` | the PostToolUse hook: writes a "search call" line into each open run after a real search, and ties a run to its session's record (`transcript:`) after `runlog.py start` |
| `hook.sh` | the hooks: installs the tools into the plugin's data folder from `deps/requirements.lock` (sh only, no Python needed), says when they are not ready, and runs `search_proof.py` with the installed Python |
| `pdf_text.py` | a PDF as two texts (sentences, and layout for tables) with pdfplumber |
| `hub_view.py` | what search-once's tab in plugboard's panel shows, as JSON: today's tokens against the daily cap and the number of runs, the latest run, and the recent topics |
| `browser_page.py` | a page through Obscura (the browser installed with the plugin) as Markdown of its article: `save.py` uses it when the usual reader got no real text and Browser is Obscura |
| `write_guard.py` | the PreToolUse hook: the plugin's workers may write only inside the research folder or an automation's run folder (never its brief.md or state.json) |
