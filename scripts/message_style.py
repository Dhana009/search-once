"""The messages a briefing sends to the person's phone, in the style their brief picks (design automations.md, section 8).

What is in this file:
- compose: the notices (title, body, url) for a style: "items" (a header, then one message per pick, so the person can
  reply to a single item), "digest" (one message grouped by category, each with its summary and link) or "headlines"
  (one message, a numbered line and link each).

Nothing here carries a file path: the person reads these on a phone, where a path on the computer opens nothing. Each
link appears once, as the last line, so it opens with a tap. Plain text only: Telegram shows markdown marks as stars.

The styles are named in settings/research.json (automations.message_styles); a brief picks one in its optional
"Message style" part, else automations.message_style applies. Code only: the picks are already ranked.
"""

TELEGRAM_LIMIT = 3800  # Telegram refuses a message over 4096 characters; leave room for relay's own prefix


def _one_line(text) -> str:
    return " ".join(str(text or "").split())


def _cut(text: str) -> str:
    return text if len(text) <= TELEGRAM_LIMIT else text[:TELEGRAM_LIMIT].rsplit("\n", 1)[0] + "\n(the rest is in the briefing file)"


def compose(style: str, name: str, picks: list, path: str) -> list:
    """[{"title", "body", "url", "link"}, ...] in the order they are sent; link is the one item a message carries,
    "" for a header or a message of several."""
    count = len(picks)
    header = f"{name}: {count} pick{'' if count == 1 else 's'}"
    if style == "headlines":
        body = "\n\n".join(f"{n}. {_one_line(i.get('line'))}\n{i['link']}" for n, i in enumerate(picks, 1))
        return [{"title": header, "body": _cut(body), "url": ""}]
    if style == "digest":
        groups = {}
        for item in picks:
            groups.setdefault(_one_line(item.get("category")).upper() or "OTHER", []).append(item)
        number, lines = 0, []
        for group, items in groups.items():
            lines.append(group)
            for item in items:
                number += 1
                lines.append(f"{number}. {_one_line(item.get('line'))}\n{item['link']}\n")
        return [{"title": header, "body": _cut("\n".join(lines).strip()), "url": ""}]
    out = [{"title": header, "body": "Reply to any message below to comment on that item.", "url": ""}]
    for number, item in enumerate(picks, 1):
        why = _one_line(item.get("reason"))
        body = (f"Why: {why}\n" if why else "") + item["link"]
        out.append({"title": f"{number}/{count} {_one_line(item.get('line'))}", "body": _cut(body), "url": "",
                    "link": item["link"]})
    return out
