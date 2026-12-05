# tests/

Run all: `python3 -m unittest discover -s tests` from the plugin folder.

| File | What it proves |
|---|---|
| `test_settings.py` | defaults are free and Sonnet medium; a person's values lie over them; a key in settings stops the plugin; the plugin ships no research; every folder has a README |
| `test_prepare.py` | each of the 12 checks catches what it guards (quotes not in the source, look-alikes, wrong pages, report numbers no note holds, and the rest); a sound research passes |
| `test_brief.py` | the brief gate passes only a complete, approved brief |
| `test_save.py` | with fake fetch tools: a fresh copy is reused, a stale web page gets a new dated copy and the old one stays, papers never go stale, a paper gets two texts, fingerprints and its licence, bad addresses are refused, a blocked page is not kept, reuse keeps Private, captions become plain text, every fetch is logged |
| `test_runlog.py` | an unapproved brief is refused and logged; runs get dated folders; the ceiling and the reading share stop new work; a running run holds its full ceiling against the day; a finished run counts only what it used |
| `test_claims.py` | the checker's input holds claim, words and context only; new claims and context land and stay located; the audit picks and counts |
| `test_run.py` | an unapproved brief starts nothing; the timer session is headless Sonnet with only the allowed tools; browser tools only when logins are on |
| `test_neo_save.py` | a BrowserOS neo output file in either shape becomes clean page text |
