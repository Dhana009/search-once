# automation-feedback

The talk about an automation that already runs. The person says what they want now (more of this, less of that, another
site, another time, a bigger or smaller run); Claude turns it into the brief's details, shows a short summary with its
cost, and on their yes adds the changed brief with `automate.py add --agreed`, which applies it at once and records it
in the automation's `changes.jsonl`. Setting a new one up is `search-once:automation-talk`, then
`search-once:automations`.
