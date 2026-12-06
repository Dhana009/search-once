# hooks

`hooks.json` tells Claude Code to run these, all through `scripts/hook.sh` (plain sh; it needs no Python):

- **When a session starts, in the background:** `hook.sh install` installs the plugin's tools into its data folder
  (`${CLAUDE_PLUGIN_DATA}`) from `deps/requirements.lock`, but only when that lock differs from the installed copy
  (the first session after an install or update). This is the pattern Claude Code's plugin docs give for dependencies.
- **Every hook:** `hook.sh` writes the Home switches Claude Code passes it (`CLAUDE_PLUGIN_OPTION_*`) to
  `${CLAUDE_PLUGIN_DATA}/home.json`, which `scripts/settings.py` reads.
- **When a session starts:** `hook.sh status` prints one line while the tools are not ready (installing, or the last
  install failed, with its log); nothing when they are.
- **After every WebSearch, WebFetch and Bash call:** `hook.sh run search_proof.py` writes a "search call" line into
  the open run logs of this session (the run is tied to the session that ran `runlog.py start`) when the call is a
  real search: a WebSearch, or a WebFetch or curl/wget of a search API in the settings. So `runlog.py end` can see that
  searches really ran (the agent's own notes are not proof). It never blocks a call, and stays quiet until the tools
  are installed.
- **Before every Write and Edit:** `hook.sh run write_guard.py` refuses a write by the plugin's own workers (helper,
  checker, writer) outside the research folder, with links and ".." resolved. Other agents and the main session are
  untouched.
- **Before every BrowserOS neo call:** `hook.sh run neo_guard.py`, a second lock since 0.7.1, when code reads neo's pages and a run's model gets no browser; in an automation run (it sets
  `SEARCH_ONCE_NEO_SITES` to the hosts in its brief's Access): refuses any neo tool that is not a reading tool, any tab
  but the one the run opened itself (a hook after `tabs` records its page id), and any page outside those hosts. A person's own session (the variable unset) is untouched. Proven
  2026-12-06 in a real headless run: Hacker News (named) opened; example.com (not named) and `act` were refused.

`hub.tsx` (named under `modules`) is search-once's link to plugboard's hub (https://github.com/Dhana009/plugboard),
by plugboard's `docs/PLUG_IN.md`. Without plugboard it shows nothing. With it:

- search-once is listed on the hub's Home with its three switches (Depth, Daily token cap, Browser, from
  `plugin.json`'s `userConfig`), and has its own short **search-once** tab: the state in a word (Ready, Installing
  n/3, Failed), today's tokens against the daily cap and the number of runs, the latest run, the recent topics
  (`scripts/hub_view.py`).
- When an install that this session saw running ends, one notice goes through the hub (success, or error with the
  step), so it reaches the person's phone when they are away.

It reads files with Claude Code's own file calls and runs the plugin's Python by its path, never through a shell, so
it works the same on Mac, Linux and Windows. `shared/render-safe.ts` is plugboard's; the hub-client region at the
end of `hub.tsx` is plugboard's too, never edited here.
