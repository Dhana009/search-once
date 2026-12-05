# hooks

`hooks.json` tells Claude Code to run these, all through `scripts/hook.sh` (plain sh; it needs no Python):

- **When a session starts, in the background:** `hook.sh install` installs the plugin's tools into its data folder
  (`${CLAUDE_PLUGIN_DATA}`) from `deps/requirements.lock`, but only when that lock differs from the installed copy
  (the first session after an install or update). This is the pattern Claude Code's plugin docs give for dependencies.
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

`hub.tsx` (named under `modules`) is search-once's link to plugboard's hub (https://github.com/Dhana009/plugboard),
by plugboard's `docs/PLUG_IN.md`. Without plugboard it shows nothing. With it:

- search-once is listed on the hub's Home and has its own **search-once** tab: whether its tools are installed
  (installing with the step, ready, or failed with the step), today's runs with their state and tokens against the
  daily cap (`scripts/hub_view.py`), and the newest front doors (`index.md`).
- When an install that this session saw running ends, one notice goes through the hub (success, or error with the
  step), so it reaches the person's phone when they are away.

It reads files with Claude Code's own file calls and runs the plugin's Python by its path, never through a shell, so
it works the same on Mac, Linux and Windows. `shared/render-safe.ts` is plugboard's; the hub-client region at the
end of `hub.tsx` is plugboard's too, never edited here.
