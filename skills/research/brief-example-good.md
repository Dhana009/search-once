# Brief: how-agents-remember

A good brief, made from a real brief on 2026-11-17 (learning-page chat). It passes
`"<python>" "<plugin>/scripts/brief.py" check`. Copy its shape, not its content. The Approval line here is an
example; a real brief quotes the person's own words from the chat where they said go.

## Your words

The person, 2026-11-17: "the main problem today we have this agent is… context rotting… agents start fresh every single time.
They don't have memory between the sessions… We'll be teaching agents. Sometimes the agents will make some mistakes…
it shouldn't make this mistakes next. It is like self-learning… some of the facts, there will be some facts which are
not true. We have to remove them and we have to update to the latest… initially, you have to teach it 5 times. After
one month, you just tell it, it gets the work done… we have to understand how people are doing, and what's working,
what's not working, and we have to understand why." On context: "this memory context is kind of mixed… they go hand in
hand… the more you load into the thing, the context increases."

## Purpose

Design. The answers to Q0–Q5 feed one design: a memory that works on any project, where the agent learns from its
mistakes and needs telling once, not five times. The design itself is built after the research; it is not a research
question.

## Questions

| # | Question | Done when | Routes |
|---|---|---|---|
| Q0 | How do memory and context work together: what is loaded, when, and how much is too much? | "Context engineering" and "harness engineering" are defined from their own sources, and one study measures where more context starts to hurt | people and companies, papers, references |
| Q1 | What kinds of memory do agents have? | Two surveys agree on a list, and each kind has an everyday example | papers, references, people and companies |
| Q2 | How do today's tools do it? | A table: how each tool stores, finds, updates and forgets | people and companies, where users talk, papers |
| Q3 | What goes wrong, and why? | Each failure has a cause shown by a study or a real user report | where users talk, papers, references |
| Q4 | How does an agent learn from its mistakes? | Three systems that measured getting better over time | papers, references, people and companies |
| Q5 | How are old facts replaced? | How three tools handle a fact that changed, and where each breaks | people and companies, where users talk, papers |

## Out of scope

Training a model's own weights (fine-tuning). Human memory science, except as everyday examples.

## Must find

| Coin | Question | Why we know it matters |
|---|---|---|
| Anthropic, "Effective context engineering for AI agents" | Q0 | The source of the term |
| CoALA paper (Sumers et al., 2023) | Q1 | Splits agent memory into kinds |
| MemGPT (now Letta) | Q2 | The first agent that managed its own memory |
| Mem0 paper | Q2 | the person named it first; a tool many people use |
| Chroma, "Context Rot" | Q3 | Measured more context hurting answers |
| Reflexion paper | Q4 | An agent that learns from its own mistakes |
| Graphiti (by Zep) | Q5 | Marks when a fact stopped being true |

## Names to pin down first

Graphify, Dropstone, Muse (the person: "Facebook has released this"), OpenAI's "harness engineering" post. Each is found
by name first, in the map step. A name found is read as a source; it is not a coin, because it was found by name and
tests nothing. A name not found is reported as not found.

## The map

A survey from the last 12 months that covers most of Q0–Q5. Known candidates: Zhang et al. (2024), Du et al. (2025).
Check for a newer one first.

## Stop rules

Stop a route when a full round on it adds nothing new. Stop a question when a whole round brings no idea that changes
its answer and all 7 coins are found, or after 4 rounds. Count each question on its own.

## Last look

Route not used yet: talks and videos (builders' conference talks). Then 10 unread results, picked at random.

## Depth

medium

## Approval

Approved by the person: 2026-11-17, "go" (example only; a real brief quotes their own words from the chat)
