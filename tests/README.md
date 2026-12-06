# tests/

Run all: `python3 -m unittest discover -s tests` from the plugin folder.

| File | What it proves |
|---|---|
| `test_settings.py` | defaults are free and Sonnet medium; a person's values lie over them; a key in settings stops the plugin; the plugin ships no research; every folder has a README |
| `test_prepare.py` | each of the 12 checks catches what it guards (quotes not in the source, look-alikes, wrong pages, report numbers no note holds, and the rest); a sound research passes |
| `test_brief.py` | the brief gate passes only a complete, approved brief |
| `test_save.py` | with fake fetch tools: a fresh copy is reused, a stale web page gets a new dated copy and the old one stays, papers never go stale, a paper gets two texts, fingerprints and its licence, bad addresses are refused, a blocked page is not kept (and says how a login page could be read), a page the usual reader cannot read is opened in Obscura, one it can read never is, Browser set to BrowserOS neo sends it to the logged-in browser, reuse keeps Private, captions become plain text, every fetch is logged |
| `test_runlog.py` | an unapproved brief is refused and logged; runs get dated folders; the ceiling and the reading share stop new work; a running run holds its full ceiling against the day; a finished run counts only what it used |
| `test_claims.py` | the checker's input holds claim, words and context only; new claims and context land and stay located; the audit picks and counts |
| `test_run.py` | an unapproved brief starts nothing; the timer session is headless Sonnet with only the allowed tools; browser tools only when logins are on |
| `test_neo_save.py` | a BrowserOS neo output file in either shape becomes clean page text |
| `test_hub_view.py` | the plugboard tab's data: today's runs and tokens, the latest run and its state, topic names each once, an empty view before the first run |
| `hub.test.tsx` | the plugboard tab and notices (run with `claude plugin test .`), with a stand-in hub (`hub.ts`, plugboard's): the short tab on terminal and desktop (no paths, no line past the panel's width), the Windows Python path, the install step, one notice when an install ends (success or error), none without plugboard |
| `test_route.py` | each source read by the cheapest way that works, Apify last; a pinned way alone; sign-in sites skip the free reads; the working way remembered and the cheaper ones retried weekly; a source no way reads skipped with each why; neo only for an automation that names it; check never pays |
| `test_apify.py` | no key skips and says where it goes; the month's cap refuses a run before it starts; each run has its cap and its real (late-written) cost logged; a slow run is aborted and its items kept; the key is never shown; the actor by site never matches a look-alike host |
| `test_speech.py` | with no model a no-caption video is skipped and says how; English speech becomes the source's text; another language is skipped with a line; 20 minutes a video and 60 a run; never the system's yt-dlp; save says why a video was not saved; an automation reads a video by its speech, not its page |
| `test_message_plan.py` | the person's own message plan needs no code; each guard on the run's messages (an unknown or repeated pick, a lost pick, a link or file path of its own, too many or too long messages, markdown, a link that is not http) fails; the fixed messages send every pick once under Telegram's limit; a failed model call falls back; the plan sees the always-list and no link |
| `test_neo.py` | the guard lets a run read only the sites its brief names, refuses every tool that acts, closing a tab and any tab the run did not open itself, and leaves a person's own session alone; a run's model never gets neo; neo not running skips its sources and says so |
| `test_empty_reads.py` | an empty, image-only or footer-only read falls to the next way and is never remembered; a YouTube channel gives its feed items, a YouTube search row lists this week's uploads; Reddit gives titles from its feed, else from neo, never Obscura; neo pages read by code (a fake neo server) with the account checked once, reading tools only, each tab closed; a neo source it cannot read (signed out, neo closed) is named in Skipped |
