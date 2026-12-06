---
name: automations
description: Sets up, lists, runs, switches on or off, and removes search-once automations, agents on a schedule on the person's own computer that look across the sources they name and bring back a short personal briefing (for example a daily AI briefing). Use when the person asks for an automation, a daily or twice-daily briefing or digest on a field, to keep them current on something on a schedule, or to see, pause, resume, change or remove one.
---

# Automations

An automation runs on the person's own computer at the times they set, searches only the places they name, keeps the
few items that matter by their own weights, and writes a briefing into the research folder
(`<research_root>/<topic>/quick/`). One hub notice per briefing; plugboard's relay may carry it to their phone.

Every command: `"<python>" "<plugin>/scripts/automate.py" <command>` (`<python>` is the plugin's own Python,
`${CLAUDE_PLUGIN_DATA}/venv/bin/python`, or `venv/Scripts/python.exe` on Windows; `<plugin>` is
`${CLAUDE_PLUGIN_ROOT}`). Run `setup.py check` first, as the research skill does.

## Setting one up: talk, check, trial, on

1. **Talk.** If the person has not yet talked it through, use `search-once:automation-talk` first and come back with its approved summary. Copy `<plugin>/skills/automations/brief-template.md` to a file in the research folder and fill it from
   the person's words; ask only for what is missing, one thing at a time. Show the default Worth it criteria and
   let them keep, reweight or replace them. `brief-example-ai-briefing.md` is a finished one. Access lists every
   source the person names (a site, a YouTube video, an X or LinkedIn search, a subreddit, or a plain topic with a
   Query and no Link). Leave Way as `auto`: the plugin reads each the cheapest way that works (a plain read, then
   Obscura if installed, then BrowserOS neo when the brief names neo for any source, then Apify with the person's
   key) and remembers
   it. A YouTube video is read by its captions, else by its
   speech on this computer once the person has said yes to the speech model in `/search-once:setup` (English only).
   A source pinned to `neo` (X signed in, for example) is read by code in neo before the run, read only (its own tab,
   then closed), with the signed-in account checked once; the run's model never gets the browser. A brief with a neo
   row also lets its auto sources fall to neo (a subreddit its feed cannot give). A read with too little real text
   counts as failed and the next way is tried. neo must be open when the run starts, else those sources are skipped
   and named. Pin a Way only when the person asks (for example LinkedIn only through Apify). Apify costs the person's own
   credit after its free monthly allowance (each run at most $0.10, the month at most $4 by default): say so before
   a source will need it. The key is one line in `~/.config/search-once/apify-key.txt`, which the person fills in
   themselves; never ask for it in the chat. `apify.py status` says whether it is there and the month's spend.
   How the phone messages are made is the optional **Message plan** part, in the person's own words (a few lines);
   offer the four example plans (one message per item, the default; one digest grouped by kind; headlines; cards, a
   bold title per item with bold labels and the link last) or their own; a plan may ask for bold on titles and labels, such as "one message for all Anthropic and OpenAI items, best first; every other item its own message". After
   ranking, the run packs the picks by it (about 5 to 10k tokens more a run); it never changes which items are picked.
   Code checks what the run wrote (every pick once, links only from the picks, bold pairs balanced and no other marks, no more
   messages or characters than the settings allow, the bold stars not counted) and, when it fails, sends one message per item and the briefing's Skipped line says why.
   After ranking, the best video and podcast picks (automations.videos: 3 a run) get their transcript (captions,
   else speech on this computer for at most 2 a run and never over 60 minutes) and a summary of about 150 words by a
   small model in its own call (its tokens count in the run's ceiling); the summary is under the pick in the briefing
   and the message plan may use it. A podcast is an Access row with its RSS feed as the Link. The optional **Copy to**
   part names one folder (a full path, never inside the plugin's folder) where each real run, not a trial, leaves a
   copy of its briefing, sources, transcripts and summaries in `<folder>/<automation>/<date-time>/`.
2. **Check the brief:** `"<python>" "<plugin>/scripts/brief.py" check <brief.md>` until it says complete, then
   `automate.py add <brief.md>`. It keeps the brief in the automations folder, off.
3. **Check access:** `automate.py check <name>`. It reaches each source once by its way and says which (an Apify
   source is only checked for its key and budget: nothing is spent before the trial). For each source not reached,
   say why in plain words and what the person can do; install nothing without their yes. A `note:` from
   `brief.py check` (a site that needs a sign-in, read with no neo row) goes to the person too.
4. **Trial:** `automate.py run <name> --trial` (a few minutes; it runs on its own). Show the person the briefing
   it prints. A trial sends no notice.
5. **On, only on their yes:** `automate.py on <name>`. Then the scheduler entry, once per computer, also only on
   their yes: `automate.py schedule status`, and `automate.py schedule install` if it is not there. Say what it
   does: every 30 minutes and at login it checks which automation is due; a time missed while the computer was off
   runs once when it is back.

## Afterwards

* `automate.py list`: each one, on or off, next and last run.
* Pause or resume: `off <name>` / `on <name>`.
* **To change one later, use `search-once:automation-feedback`**: it talks the change through with the person and,
  on their yes to its summary, adds the brief with `add <brief.md> --agreed "<summary>"`. The agreement is the
  approval: it stays on, keeps its seen list, and the change is recorded in its `changes.jsonl`; only new or changed
  Access sources are checked, and each that cannot be read is named to the person. A change that costs more (a bigger
  Size, more runs, a source that may need Apify) is refused unless the summary they agreed states the cost. A brief
  added again without `--agreed` goes off and needs a new trial and their yes; an unchanged one keeps its state. A Never entry may end "(until YYYY-MM-DD)" or "(paused)"; "less like this" adds a Never line.
* For one day only, other weights or count: write `today.json` in the automation's folder:
  `{"date": "YYYY-MM-DD", "weights": {"<criterion>": <weight>}, "count": <n>}`; it is ignored after that day.
* Remove: `remove <name>`. Its briefings stay in the research folder; ask before `remove <name> --briefings`.

Costs: each run stops at its Size (ultra-light: 300k tokens, a dollar stop of about $0.90), and the daily token cap
covers research and automations together. Writing the phone messages by the plan is part of that run (about 5 to 10k
tokens, a guess until the pilot).
