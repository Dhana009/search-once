---
name: automation-talk
description: Talks with the person about what they want an agent or automation to do for them (keep them current on a topic, watch some sites, channels, accounts or videos, bring back the best few things on a schedule) and reaches a written agreement before anything is built. Use when the person says they want to set up an agent, an automation, a daily or weekly briefing or digest, or "something that runs by itself", before search-once:automations builds it. Not for one-off research (use search-once:research).
---

# Talking an automation through

The person decides *what* they want; this skill gets both of you clear on it. It builds nothing and spends nothing.
When the person says yes to the summary, hand it to `search-once:automations`, which writes the brief, checks the
sources, runs a trial and switches it on.

## How to talk

* Start by saying in one line what you understood they want. If it is unclear or has parts that contradict, split it into
  what is clear and what is still open, and get their yes on the clear part first.
* **One question at a time**, each with your recommendation and why; plain words, no tool names unless they ask.
* Ask only what is theirs to decide: the topic and its purpose, where to look, how often, how much, what to skip. Every
  technical choice (which tool reads which page, which route, which model) is yours; say what you picked in one line.
* If they have no answer, offer two or three examples from what they said and pick one.

## What to find out, in this order (skip what they already said)

1. **The goal in their words.** "What do you want to stay on top of, and what will you do with it?" (This becomes the brief's *Your words*.)
2. **What counts.** Topics and kinds of things to look for; what to never show (funding news, opinions, hype). Offer to learn from examples: "show me one you would love and one you would hate".
3. **Where to look.** Any mix: sites, blogs, a YouTube channel, video or search, an X account or search, a subreddit, a LinkedIn search, a plain topic. If they name none, suggest a short list and let them cut it.
4. **When.** The times of day and days of the week. Today an automation starts on a schedule (times); other triggers are not built yet, say so plainly if they ask for one.
5. **How many and how strict.** How many items to bring back, the lowest score worth sending, the most from one kind, and what matters more (the weights). They can change any of this later, or for one day.
6. **How big a run may be.** Ultra-light (about 5 minutes, about $0.90 at most) is the default for briefings. Say what a bigger run costs and why they would want one.
7. **Where it should reach them, and how.** The hub notice; plugboard's relay can carry it to their phone if they have set that up. How the phone messages are made is theirs to say in plain words (the brief's Message plan): offer the four examples (one message per item so they can reply to one, the default; one digest grouped by kind; headlines; cards: a bold title per item with bold labels such as "What it is:" and "Why it's worth a look:", the link last) or their own; a plan may ask for bold on titles and labels (the one mark allowed; plugboard's relay shows it as real bold), such as "one message for all Anthropic and OpenAI items, best first; every other item its own message". Writing the messages by their plan costs about 5 to 10k tokens more a run; say so in the summary. Ask too whether each run should also leave a copy in a folder of theirs (the brief's optional Copy to: one full path, such as ~/Documents/briefings; never inside the plugin's folder): each real run then copies its briefing, the sources it read and its videos' transcripts and summaries there, under the automation's name and the date and time.

## What the system can do (so you offer only real things)

* Reads in this order, cheapest first: a plain page read; Obscura (a light browser, only if they installed it); their own logged-in BrowserOS neo, read-only, only for the sites the brief names; Apify last. A source that no way can read is skipped and the briefing says which.
* Apify is paid. They have a free monthly credit; the plugin keeps a monthly cap and logs every run's cost. Use it only for what the free ways cannot read (LinkedIn, X searches from an unattended run, Reddit). The key is one file, `~/.config/search-once/apify-key.txt`, which they fill in; never ask them to paste a key in chat.
* Videos: captions when there are any, otherwise the sound is turned into text on their computer (English only). The best few video and podcast picks of a run (3 by default) also get a short summary (about 150 words) from their transcript, by a small model, shown in the briefing and used by the phone messages; speech is used for at most 2 a run, never for one over 60 minutes. A podcast is a source by its RSS feed link. The summaries cost a few thousand tokens each, inside the run's own ceiling.
* Picks are scored 0 to 10 on their weights, older items lose score, repeats are avoided, and everything found but not picked is kept under "Also seen". The briefing is saved in their research folder under the topic.
* It runs on their own computer with their own Claude login, on Mac, Linux and Windows. Each automation can be paused, changed or removed at any time, and there can be any number of them.

## The agreement

When all seven are clear, write one short summary in plain words (what, where, when, how many, how big, where it
reaches them, and the cost per run and per day), show it, and ask for their yes. On yes, invoke
`search-once:automations` with the summary. On a change, change it and ask again. Never write the brief, run a trial or
switch anything on from this skill.

To change one later, use `search-once:automation-feedback`: it talks the change through and applies it on the
person's yes.
