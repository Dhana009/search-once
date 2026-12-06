"""Ranks a briefing's candidates: many found, a few kept (design automations.md, section 4b). Code, not the model.

What is in this file:
- link_key: one form of a link, so the same page from two sources is one item.
- merge: candidates with the same link become one (each criterion keeps its best score; sources are counted).
- score: an item's criteria scores (0 to criterion_max each) times their weights, on a 0 to 10 scale.
- aged: the score halved every half_life_hours since the item's date.
- rank: drops what was sent before or is in Never, scores, ages, then picks by relevance minus repetition (MMR),
  at or above the minimum, at most the count and at most most_per_category per category; the rest is "Also seen".

The model's only part is candidates.json: each item's line, link, date, category, a 0 to criterion_max score per
criterion and a one-line reason. Everything here is deterministic: the same candidates always give the same briefing.
Likeness for MMR is the overlap of the words of two items' lines and categories (Jaccard), as no embeddings are at hand.
"""

import datetime
import re
import urllib.parse

WORD = re.compile(r"[a-z0-9]+")
TRACKING = ("utm_", "ref", "fbclid", "gclid")


def link_key(link: str) -> str:
    """The link without its scheme, "www.", fragment, tracking parameters or trailing slash, in lower-case host."""
    parts = urllib.parse.urlsplit(str(link).strip())
    host = parts.netloc.lower().removeprefix("www.")
    query = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
             if not k.lower().startswith(TRACKING)]
    path = parts.path.rstrip("/")
    tail = "?" + urllib.parse.urlencode(query) if query else ""
    return f"{host}{path}{tail}"


def _when(text) -> datetime.datetime:
    """An item's date as an aware time; None when it has none that can be read."""
    try:
        when = datetime.datetime.fromisoformat(str(text).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return when if when.tzinfo else when.astimezone()


def merge(candidates: list) -> list:
    """One item per link: the first item's words, each criterion's best score, the newest date, the source count."""
    merged = {}
    for item in candidates:
        if not isinstance(item, dict) or not str(item.get("link", "")).strip():
            continue
        key = link_key(item["link"])
        scores = {str(k).strip().lower(): v for k, v in (item.get("scores") or {}).items()}
        if key not in merged:
            merged[key] = dict(item, scores=scores, sources=1, key=key)
            continue
        one = merged[key]
        one["sources"] += 1
        for name, value in scores.items():
            one["scores"][name] = max(_number(value), _number(one["scores"].get(name)))
        new, old = _when(item.get("date")), _when(one.get("date"))
        if new and (old is None or new > old):
            one["date"] = item.get("date")
    return list(merged.values())


def _number(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _find(scores: dict, name: str):
    """The model's key for a criterion, or None: its own name, or a shorter name whose words are all in it."""
    name = name.strip().lower()
    if name in scores:
        return name
    words = set(WORD.findall(name))
    for key in scores:
        found = set(WORD.findall(key))
        if found and found <= words:
            return key
    return None


def _criterion_value(scores: dict, name: str) -> float:
    """The model's score for a criterion: its own name, or a shorter name whose words are all in it ("Use" for
    "You can use it, or it changes something you do"), since the model often shortens long names (2026-12-06 trial)."""
    key = _find(scores, name)
    return _number(scores[key]) if key is not None else 0.0


def score(item: dict, criteria: list, most: int) -> float:
    """0 to 10: each criterion's score (clipped to 0..most) times its weight, over the most it could be."""
    total = sum(c["weight"] for c in criteria) * most
    if total <= 0:
        return 0.0
    got = sum(min(max(_criterion_value(item["scores"], c["name"]), 0), most) * c["weight"] for c in criteria)
    return 10 * got / total


def aged(value: float, date, now: datetime.datetime, half_life_hours: float) -> float:
    """The score halved every half_life_hours since date; an item with no date, or a future one, is not aged."""
    when = _when(date)
    if when is None or half_life_hours <= 0:
        return value
    hours = max(0.0, (now - when).total_seconds() / 3600)
    return value * 0.5 ** (hours / half_life_hours)


def _words(item: dict) -> set:
    return set(WORD.findall(f"{item.get('line', '')} {item.get('category', '')}".lower()))


def likeness(one: dict, other: dict) -> float:
    """How alike two items read, 0 to 1: the share of their words in common."""
    a, b = _words(one), _words(other)
    return len(a & b) / len(a | b) if a | b else 0.0


def always(item: dict, hosts: list) -> bool:
    """True when the item's link is on a host (or host and path start) the brief says to always list."""
    link = str(item.get("link", "")).lower().split("://")[-1].removeprefix("www.")
    return any(link.startswith(h.removeprefix("www.")) or link.split("/")[0].endswith("." + h) for h in hosts if h)


def banned(item: dict, never: list) -> str:
    """The Never entry an item falls under, or "": any comma-separated term of an entry found as whole words."""
    text = " " + " ".join(WORD.findall(f"{item.get('line', '')} {item.get('category', '')}".lower())) + " "
    for entry in never:
        for term in entry.split(","):
            words = " ".join(WORD.findall(term.lower()))
            if words and f" {words} " in text:
                return entry
    return ""


def rank(candidates: list, brief: dict, seen: set, now: datetime.datetime, values: dict) -> dict:
    """{"picks", "also", "sent_before", "never"}: picks in order, each with its "score"; the rest by score."""
    auto = values["automations"]
    items, sent_before, never = [], 0, 0
    for item in merge(candidates):
        if item["key"] in seen:
            sent_before += 1
        elif banned(item, brief["never"]):
            never += 1
        else:
            raw = score(item, brief["criteria"], auto["criterion_max"])
            item["score"] = round(aged(raw, item.get("date"), now, auto["half_life_hours"]), 1)
            items.append(item)
    if any(i["scores"] for i in items) and not any(_find(i["scores"], c["name"]) is not None
                                                    for i in items for c in brief["criteria"]):
        raise ValueError("the scores the run wrote match none of the brief's criteria names")
    oldest = datetime.datetime.min.replace(tzinfo=datetime.timezone.utc)
    # Highest score first; a tie goes to the newer item, then the link, so the order never depends on the input's.
    items.sort(key=lambda i: (-i["score"], -(_when(i.get("date")) or oldest).timestamp(), i["key"]))
    weight, picks, per_kind = auto["mmr_weight"], [], {}
    hosts = brief.get("always") or []
    recent = datetime.timedelta(days=auto["always_days"])
    # Never dropped: not by the minimum, the count or the kind limit; only a post newer than always_days (or undated).
    forced = [i for i in items if always(i, hosts) and (_when(i.get("date")) is None or now - _when(i.get("date")) <= recent)]
    for one in forced:
        one["always_listed"] = one["score"] < brief["minimum_score"]  # listed only because the person said to
        picks.append(one)
        kind = str(one.get("category", "")).strip().lower()
        per_kind[kind] = per_kind.get(kind, 0) + 1
    pool = [i for i in items if i["score"] >= brief["minimum_score"] and i not in forced]
    while pool and len(picks) < brief["count"]:
        allowed = [i for i in pool
                   if per_kind.get(str(i.get("category", "")).strip().lower(), 0) < brief["most_per_category"]]
        if not allowed:
            break
        best = max(allowed, key=lambda i: (weight * i["score"] / 10
                                           - (1 - weight) * max([likeness(i, p) for p in picks] or [0.0]),
                                           -items.index(i)))
        picks.append(best)
        pool.remove(best)
        kind = str(best.get("category", "")).strip().lower()
        per_kind[kind] = per_kind.get(kind, 0) + 1
    return {"picks": picks, "also": [i for i in items if i not in picks], "sent_before": sent_before,
            "never": never}
