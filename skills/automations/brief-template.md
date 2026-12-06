# Automation: <fill: short name, letters, digits and dashes>

automation v1

An automation's brief: what it looks for, where, how it picks, and when it runs (design: automations.md, the contract).
Setup writes it from the person's words and asks only for what is missing. Check it with
`"<python>" "<plugin>/scripts/brief.py" check <path to brief.md>`, then `automate.py add <brief.md>`.
Times are the computer's own clock. Every part below is needed except Topic, Always list, Message style, Message
plan and Copy to.

## Your words

<fill: what the person asked, in their own words>

## Look for

<fill: the kinds of things to bring back, one per line>

## Where

<fill: the places to look, one per line, in plain words>

## Worth it

How each item is scored: every criterion scores 0, 1 or 2, times its weight; the total is put on a 0 to 10 scale.
Reweight, replace or add rows with the person.

| Criterion | Weight |
|---|---|
| Fits what you care about (Look for) | 3 |
| You can use it, or it changes something you do | 2 |
| New to you | 2 |
| Covered by several independent sources | 1 |
| From the maker or a trusted source | 1 |
| Fresh (since the last run) | 1 |

## Never

<fill: what never to bring back, one per line starting "- "; an entry may end "(until YYYY-MM-DD)" or "(paused)">

## Always list

Optional. Hosts whose new posts are always listed, even under the minimum score and the count (one per line, "- anthropic.com"; a host and path start such as "github.com/anthropics" also works). Leave the part out when nothing needs it.

## Message style

Optional. Names one of the example message plans: "items" (a header, then one message per pick with its summary and link, so you can reply to a single item; the default), "digest" (one message grouped by kind, each with its summary and link) "headlines" (one message, a numbered line and link each) or "cards" (one message per source, a bold title per item, bold labels such as "What it is:" and "Why it's worth a look:", the link last). Leave the part out for the default, or write a Message plan instead.

## Message plan

Optional. How the phone messages are made, in the person's own plain words, a few lines; it replaces Message style. After ranking, the run packs the picks into messages by it (about 5 to 10k tokens more a run); it never changes which items are picked. It may use each pick's line, reason, category, source, score and whether it is on the Always list, and may ask for bold on titles and labels (the one mark allowed). For example: "One message with all Anthropic and OpenAI items, best first. Every other item its own message, so I can reply to it." Leave the part out for the default.

## Bring back

Count: 5
Minimum score: 5
Most per category: 2

## When

<fill: one time per line, "- HH:MM", optionally followed by days such as "mon,wed,fri"; no days means every day>

## Size

ultra-light

## Access

One row per source the run may read: a site, a YouTube channel or video, an X account or search, a LinkedIn search,
a subreddit, or a plain topic (no Link, a Query). Way: auto (the default: the cheapest way that works, free first,
Apify last), or one pinned: web (a plain read), obscura, neo (a signed-in page in BrowserOS neo) or apify. Query: the
search words for a search source or a topic (optional). Actor: an Apify actor to use (optional; else one is picked by
site).

| Source | Link | Way | Query | Actor |
|---|---|---|---|---|
| <fill: source name> | <fill: https://… (empty for a topic)> | auto | | |

## Report to

hub notice

## Topic

<fill: the research topic the briefings go to, or "none" to use the automation's name>

## Copy to

Optional. One folder, as a full path (`~/Documents/briefings`, or on Windows `C:\Users\you\Briefings`), where each real run (not a trial) also leaves a copy of its briefing, the sources it read and its videos' transcripts and summaries, in `<folder>/<automation>/<date-time>/`. Never inside the plugin's folder. A copy that fails only adds a line to the briefing's Skipped line. Leave the part out, or write "none", for no copy.
