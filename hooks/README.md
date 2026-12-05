# hooks

`hooks.json` tells Claude Code to run these, all through `scripts/hook.sh` (plain sh; it needs no Python):

- **When a session starts, in the background:** `hook.sh install` installs the plugin's tools into its data folder
  (`${CLAUDE_PLUGIN_DATA}`) from `deps/requirements.lock`, but only when that lock differs from the installed copy
  (the first session after an install or update). This is the pattern Claude Code's plugin docs give for dependencies.
- **When a session starts:** `hook.sh status` prints one line while the tools are not ready (installing, or the last
  install failed, with its log); nothing when they are.
- **Before every Write and Edit:** `hook.sh guard` refuses (exit 2) a helper's (subagent's) write to a file inside the
  plugin folder, so a planted line in a page cannot make a helper change a plugin script. Other writes pass.
- **After every WebSearch, WebFetch and Bash call:** `hook.sh run search_proof.py` writes a "search call" line into
  the open run logs of this session (the run is tied to the session that ran `runlog.py start`) when the call is a
  real search: a WebSearch, or a WebFetch or curl/wget of a search API in the settings. So `runlog.py end` can see that
  searches really ran (the agent's own notes are not proof). It never blocks a call, and stays quiet until the tools
  are installed.
- **Before every Write and Edit:** `hook.sh run write_guard.py` refuses a write by the plugin's own workers (helper,
  checker, writer) outside the research folder, with links and ".." resolved. Other agents and the main session are
  untouched.
