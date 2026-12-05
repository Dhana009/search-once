# Brief: <fill: report name>

The research brief: filled with the person before any search. Copy this file to `notes/<report-name>/brief.md`, draft every
part from the person's words, ask them only for what is missing, and replace every fill-in. Check it with
`"<python>" "<plugin>/scripts/brief.py" check <path to brief.md>`. When it says only Approval is left, show the person the
brief and ask for go. The research starts only when the check passes.
What a finished brief looks like: `brief-example-good.md`; the usual mistakes, some the check cannot catch:
`brief-example-bad.md`.

The numbers to use by default (fewest routes, how many coins, most rounds, the last-look size) are in
`settings/research.json`. Under "The map", also list the exact paths of any saved source indexes to reuse
(`<research_root>/<topic>/sources/<name>/README.md`); a run has no Grep or Glob to find them.

## Your words

<fill: the person's brief, in their own words, as they said it>

## Purpose

<fill: what the research is for: explain, use, judge or design, and what will be done with it>

## Questions

One row per question. "Done when" says what answer ends the question. Routes are the ways to search it (step 4):
papers, references, people and companies, where users talk, talks and videos.

| # | Question | Done when | Routes |
|---|---|---|---|
| Q0 | <fill: the question> | <fill: what answer ends it> | <fill: 3 or more routes, with commas> |

## Out of scope

<fill: what this research will not cover, or "none">

## Must find

Coins (step 2): sources we already know exist. The search must find them by itself, never by their name.

| Coin | Question | Why we know it matters |
|---|---|---|
| <fill: the source> | <fill: Q number> | <fill: why it must turn up> |

## Names to pin down first

<fill: half-remembered names to find by name first (in the map step), or "none". A name searched by name tests
nothing, so it never becomes a coin>

## The map

<fill: the survey to read first (step 3): a recent one that covers most questions; "check for a newer one first">

## Stop rules

<fill: stop a route when a round adds nothing new; stop a question when a whole round brings no idea that changes its answer and every coin is found, or at the default most rounds unless the person names another number; any change the person asked for>

## Last look

<fill: the route not used yet, and how many unread results are picked at random (step 7)>

## Depth

<fill: light, medium or deep (sizes in the plugin's settings, "depths": light 5 sources, one reader each, Claude writes a short report; medium 10 sources; deep 30 sources and 2 rounds). Leave "light" if unsure.>

## Approval

Approved by the person: <fill: the date (YYYY-MM-DD), and their words in quotes when they said go>
