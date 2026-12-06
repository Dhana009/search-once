"""The phone messages of a briefing, made by the person's Message plan (design automations.md, "The message plan").

What is in this file:
- plan_text: the plan in force for a brief: its own "Message plan" part, else the example plan its "Message style"
  names, else the default (automations.message_plan); the example plans are text in settings, not layouts in code.
- picks_view: the ranked picks as the model sees them, numbered, with no link: line, reason, category, source, score,
  always_listed (on the brief's Always list).
- prompt: what finish prints for the run's own session: the plan, the picks, the rules and the send command.
- check: the guards on the model's messages.json; gives the notices with the links put in, or why it failed.
- fallback: the default "items" plan in fixed code, no model: a header, then one message per pick.
- compose: messages.json checked, else the fallback and why ("message plan not used: <why>" in the briefing).

Ranking stays in rank.py: the plan never changes which items are picked, only how they are packed into messages. The
model writes no web address: it writes {3} where pick 3's link goes, and code puts the link there. Every number (the
most messages, the most characters, the plan's length) is a setting under automations.
"""

import json
import re
import urllib.parse

import rank

PLACEHOLDER = re.compile(r"\{(\d+)\}")
OWN_LINK = re.compile(r"[a-z][a-z0-9+.-]*://|\bwww\.", re.I)
FILE_PATH = re.compile(r"(?<![\w.])(?:[A-Za-z]:[\\/]|~[\\/]|/(?:[\w.-]+/)+[\w.-]*)")
NOT_PLAIN = re.compile(r"```|\*\*|\]\(|</?[a-zA-Z][^>]*>")


def _one_line(text) -> str:
    return " ".join(str(text or "").split())


def plan_text(brief: dict, values: dict) -> str:
    """The plan in force: the brief's own words, else the example plan its Message style names, else the default."""
    if brief.get("plan"):
        return brief["plan"]
    plans = values["automations"]["message_plans"]
    return plans.get(brief.get("style"), plans[values["automations"]["message_plan"]])


def _host(link: str) -> str:
    return urllib.parse.urlsplit(str(link)).netloc.lower().removeprefix("www.")


def picks_view(picks: list, always_hosts: list) -> list:
    """The picks numbered from 1, best first, as the plan may use them; no link (code puts it in)."""
    return [{"number": number, "line": _one_line(item.get("line")), "reason": _one_line(item.get("reason")),
             "category": _one_line(item.get("category")), "source": _host(item.get("link", "")),
             "score": item.get("score"), "always_listed": rank.always(item, always_hosts),
             "link_chars": len(str(item.get("link", "")))}
            for number, item in enumerate(picks, 1)]


def prompt(plan: str, view: list, messages_path: str, send_command: str, values: dict) -> str:
    """The step the run's session does after ranking: write messages.json by the plan, then run send."""
    auto = values["automations"]
    picks = "\n".join(json.dumps(one, ensure_ascii=False) for one in view)
    return (
        "Ranked. Now write the phone messages by the person's message plan. The plan only packs the picks below into "
        "messages; it never adds, drops or reorders what was picked.\n\n"
        f"Message plan:\n{plan}\n\n"
        f"The picks, best first ({len(view)}):\n{picks}\n\n"
        f"Write JSON to {messages_path}: [{{\"title\": \"...\", \"body\": \"...\", \"picks\": [numbers]}}], the "
        "messages in the order they are sent. Rules: every pick number in exactly one message's picks, once; write no "
        "web address and no file path: where a pick's link goes, write {n} in that message's body (code puts the link "
        "there, link_chars long), once for each pick in its picks and for no other; no {n} in a title; plain text, no "
        f"markdown; at most {auto['max_messages']} messages, each at most {auto['telegram_limit']} characters with "
        f"its title and links. Then run the send command, exactly as written, and end: {send_command}")


def _web(link: str) -> bool:
    return urllib.parse.urlsplit(str(link)).scheme.lower() in ("http", "https")


def check(messages, picks: list, values: dict) -> tuple:
    """(notices, "") when the messages keep every guard, else ([], why). A notice is {title, body, link}: link is the
    one item a message carries, so a phone reply comments on it; "" for a message of none or several."""
    auto = values["automations"]
    if not isinstance(messages, list) or not messages or not all(
            isinstance(m, dict) and isinstance(m.get("title"), str) and isinstance(m.get("body"), str)
            and isinstance(m.get("picks"), list) for m in messages):
        return [], "messages.json is not a list of {title, body, picks}"
    if len(messages) > auto["max_messages"]:
        return [], f"{len(messages)} messages, at most {auto['max_messages']}"
    placed = {}
    for at, one in enumerate(messages, 1):
        title, body = one["title"], one["body"]
        if not title.strip():
            return [], f"message {at} has no title"
        for text in (title, body):
            if OWN_LINK.search(text):
                return [], f"message {at} writes a web address of its own"
            if FILE_PATH.search(text):
                return [], f"message {at} holds a file path"
            if NOT_PLAIN.search(text):
                return [], f"message {at} is not plain text"
        if PLACEHOLDER.search(title):
            return [], f"message {at} puts a link in its title"
        named = [int(n) for n in PLACEHOLDER.findall(body)]
        listed = one["picks"]
        for number in listed + named:
            if not isinstance(number, int) or isinstance(number, bool) or not 1 <= number <= len(picks):
                return [], f"message {at} names {number}, not a pick (1 to {len(picks)})"
        if sorted(named) != sorted(set(listed)) or len(set(listed)) != len(listed):
            return [], f"message {at}: its picks and the links in its body differ (each pick once, its {{n}} once)"
        for number in listed:
            if number in placed:
                return [], f"pick {number} is in messages {placed[number]} and {at}"
            placed[number] = at
    lost = [n for n in range(1, len(picks) + 1) if n not in placed]
    if lost:
        return [], f"pick{'s' if len(lost) > 1 else ''} {', '.join(map(str, lost))} in no message"
    notices = []
    for at, one in enumerate(messages, 1):
        for number in one["picks"]:
            if not _web(picks[number - 1].get("link", "")):
                return [], f"pick {number}'s link is not http or https"
        body = PLACEHOLDER.sub(lambda m: str(picks[int(m.group(1)) - 1]["link"]), one["body"])
        title = _one_line(one["title"])
        if len(title) + 1 + len(body) > auto["telegram_limit"]:
            return [], f"message {at} is {len(title) + 1 + len(body)} characters, at most {auto['telegram_limit']}"
        link = picks[one["picks"][0] - 1]["link"] if len(one["picks"]) == 1 else ""
        notices.append({"title": title, "body": body.strip(), "link": link})
    return notices, ""


def _cut(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit].rsplit("\n", 1)[0]


def fallback(name: str, picks: list, values: dict) -> list:
    """The default "items" plan with no model: a header, then one message per pick with its reason and link (a link
    only when it is http or https). Every pick once; each message under telegram_limit."""
    auto = values["automations"]
    count = len(picks)
    out = [{"title": f"{name}: {count} pick{'' if count == 1 else 's'}", "body": auto["message_reply_hint"],
            "link": ""}]
    for number, item in enumerate(picks, 1):
        link = str(item.get("link", "")) if _web(item.get("link", "")) else ""
        why = _one_line(item.get("reason"))
        title = _cut(f"{number}/{count} {_one_line(item.get('line'))}", auto["telegram_limit"] // 2)
        body = _cut(f"Why: {why}" if why else "", auto["telegram_limit"] - len(title) - len(link) - 2)
        out.append({"title": title, "body": "\n".join(part for part in (body, link) if part), "link": link})
    return out


def compose(name: str, picks: list, path, values: dict) -> tuple:
    """(notices, why): the run's messages.json when it keeps every guard (why ""), else the fallback and why not."""
    try:
        messages = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return fallback(name, picks, values), "the run wrote no messages (it stopped, or its model call failed)"
    except (OSError, ValueError) as error:
        return fallback(name, picks, values), f"messages.json could not be read ({error.__class__.__name__})"
    notices, why = check(messages, picks, values)
    return (notices, "") if not why else (fallback(name, picks, values), why)
