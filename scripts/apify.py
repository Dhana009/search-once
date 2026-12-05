"""Runs one named Apify actor within its money caps, for a source no free route can read (design automations.md, 4c).

Commands ("<python>" "<plugin>/scripts/apify.py" ...):
  status                               whether the key file is there and this month's spend against the cap
  run <actor> --input <json> [--limit N] [--cap USD]   one run, its items as JSON lines (for a small trial)

What is in this file:
- key: the person's Apify key from apify.key_file (~/.config/search-once/apify-key.txt on every system), or "".
- month: this month's spend and Apify's own limit, from /v2/users/me/limits.
- refusal: why a run may not start (no key, the month's cap would be passed), or "".
- actor_for / actor_input: the actor a source uses (its Actor column, else by its site) and that actor's input.
- run: one actor run with maxTotalChargeUsd, waited for; a run still READY or RUNNING after apify.wait_seconds is
  aborted and its items so far kept; its real cost (usageTotalUsd) is appended to apify-spend.jsonl.
- read: the router's Apify step: (text, "") or ("", why).

The key is sent only in the Authorization header, never in a link, a log, a file other than its own, or output.
Apify money and Claude tokens are counted apart: the brief's Size and the daily token cap are not changed by this.
"""

import argparse
import datetime
import json
import os
import pathlib
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import settings

DONE = ("SUCCEEDED", "FAILED", "ABORTED", "TIMED-OUT")


def _values() -> dict:
    return settings.load()["apify"]


def key_path() -> pathlib.Path:
    return pathlib.Path(_values()["key_file"]).expanduser()


def key() -> str:
    """The key alone (the file's first line, trimmed), or "" when the file is missing or empty."""
    try:
        lines = key_path().read_text(encoding="utf-8").strip().splitlines()
    except OSError:
        return ""
    return lines[0].strip() if lines else ""


def _call(method: str, path: str, token: str, query: dict = None, body=None, timeout: int = 90) -> dict:
    """One Apify API call; gives the answer's "data". Raises RuntimeError with a reason that never holds the key."""
    link = _values()["api"].rstrip("/") + path + ("?" + urllib.parse.urlencode(query) if query else "")
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(link, data=data, method=method, headers={
        "Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:  # noqa: S310 - Apify's own API address
            found = json.loads(answer.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"Apify said HTTP {error.code} for {path.split('?')[0]}") from None
    except (urllib.error.URLError, OSError, ValueError) as error:
        raise RuntimeError(f"Apify not reached ({getattr(error, 'reason', error.__class__.__name__)})") from None
    return found.get("data", found) if isinstance(found, dict) else found


def month(token: str) -> dict:
    """{"used": dollars spent this month, "limit": Apify's own monthly limit}, from /v2/users/me/limits."""
    found = _call("GET", "/users/me/limits", token, timeout=30)
    return {"used": float(found["current"]["monthlyUsageUsd"]),
            "limit": float(found["limits"]["maxMonthlyUsageUsd"])}


def refusal(token: str, cap: float) -> str:
    """Why a run with this cap may not start, or "": no key, Apify unreadable, or used + cap past the month's cap."""
    if not token:
        return f"no Apify key in {key_path().as_posix()} (setup explains how to add one)"
    try:
        spent = month(token)
    except (RuntimeError, KeyError, TypeError, ValueError) as error:
        return f"Apify's spending could not be read, so nothing was spent ({error})"
    allowed = float(_values()["monthly_cap_usd"])
    if spent["used"] + cap > allowed:
        return (f"Apify budget: ${spent['used']:.2f} of ${allowed:g} used this month, and a run may cost up to "
                f"${cap:.2f}")
    return ""


def _site(link: str) -> str:
    """host and path, lower case, without www. or m., for matching apify.actors_by_site."""
    parts = urllib.parse.urlsplit(link or "")
    host = (parts.hostname or "").removeprefix("www.").removeprefix("m.")
    return host + parts.path.lower()


def actor_for(row: dict) -> str:
    """The row's Actor column, else the default actor for its site (apify.actors_by_site), else ""."""
    if row.get("actor"):
        return row["actor"]
    site = _site(row.get("link", ""))
    for prefix, actor in _values()["actors_by_site"].items():
        # "x.com" matches x.com/… but never x.company.com; "youtube.com/watch" matches that path and below.
        if site == prefix or site.startswith(prefix + ("" if "/" in prefix else "/")):
            return actor
    return ""


def _fill(template, words: dict):
    """The input template with "{query}", "{link}" and "{limit}" filled ("{limit}" alone becomes a number)."""
    if isinstance(template, dict):
        return {k: _fill(v, words) for k, v in template.items()}
    if isinstance(template, list):
        return [_fill(v, words) for v in template]
    if template == "{limit}":
        return words["limit"]
    if isinstance(template, str):
        return template.replace("{query}", words["query"]).replace("{link}", words["link"])
    return template


def actor_input(actor: str, row: dict, limit: int) -> dict:
    """The input for an actor from apify.inputs; None for an actor with no input known (it is never guessed)."""
    template = _values()["inputs"].get(actor)
    if template is None:
        return None
    return _fill(template, {"query": row.get("query") or row.get("source", ""), "link": row.get("link", ""),
                            "limit": limit})


def log_spend(entry: dict) -> None:
    """Appends one run's real cost to <automations folder>/apify-spend.jsonl."""
    path = settings.automations_folder() / _values()["spend_file"]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as out:
        out.write(json.dumps(entry, ensure_ascii=False) + "\n")


def run(actor: str, given: dict, token: str, cap: float, limit: int, who: str = "", source: str = "",
        clock=time.monotonic, wait: int = None, pause=None) -> dict:
    """One actor run: {"status", "items", "usd", "run"}. Waits up to apify.wait_seconds; a run still READY or
    RUNNING then is aborted (no more charges) and its items so far are kept. The real cost is always logged."""
    wait = int(_values()["wait_seconds"] if wait is None else wait)
    path = "/acts/" + actor.replace("/", "~") + "/runs"
    started = _call("POST", path, token, {"maxTotalChargeUsd": f"{cap:.2f}", "maxItems": limit,
                                          "waitForFinish": min(wait, 60)}, given)
    deadline = clock() + wait
    one = started
    while one.get("status") not in DONE and clock() < deadline:
        one = _call("GET", f"/actor-runs/{started['id']}", token,
                    {"waitForFinish": max(1, min(60, int(deadline - clock())))})
    status = one.get("status", "")
    if status not in DONE:
        _call("POST", f"/actor-runs/{started['id']}/abort", token)
        one = _call("GET", f"/actor-runs/{started['id']}", token)
        status = f"aborted after {wait} s ({status})"
    items = []
    if one.get("defaultDatasetId"):
        items = _call("GET", f"/datasets/{one['defaultDatasetId']}/items", token,
                      {"clean": "true", "format": "json", "limit": limit})
    usd = float(one.get("usageTotalUsd") or 0)
    for _ in range(int(_values()["usage_tries"])):
        if usd > 0 or not items:
            break
        # Apify writes a run's cost a few seconds after it ends: right after SUCCEEDED, a run of 3 tweets showed
        # usageTotalUsd 0, then 0.0012 (2026-12-06). Look again before logging it.
        (pause or time.sleep)(3)
        usd = float(_call("GET", f"/actor-runs/{started['id']}", token).get("usageTotalUsd") or 0)
    log_spend({"at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"), "automation": who,
               "source": source, "actor": actor, "run": started["id"], "status": status, "usd": round(usd, 4),
               "cap": cap})
    return {"status": status, "items": items if isinstance(items, list) else [], "usd": usd, "run": started["id"]}


def text(source: str, actor: str, items: list) -> str:
    """The items as Markdown for the run to read: one line of compact JSON each, cut at apify.item_chars."""
    most = int(_values()["item_chars"])
    lines = [f"# {source} (Apify actor {actor}, {len(items)} items)", ""]
    lines += ["- " + json.dumps(item, ensure_ascii=False)[:most] for item in items]
    return "\n".join(lines) + "\n"


def read(row: dict, who: str = "", paid: bool = True) -> tuple:
    """The router's Apify step for one Access row: (text, "") when items came back, else ("", why).

    paid=False (automate.py check) checks the actor, the key and the month's budget, and runs nothing: ("", "") then
    means ready."""
    actor = actor_for(row)
    if not actor:
        return "", "no Apify actor for this site (name one in the Actor column)"
    values = _values()
    limit, cap = int(values["max_items"]), float(values["run_cap_usd"])
    given = actor_input(actor, row, limit)
    if given is None:
        return "", f"no input known for the actor {actor} (apify.inputs in the settings)"
    token = key()
    why = refusal(token, cap)
    if why or not paid:
        return "", why
    try:
        done = run(actor, given, token, cap, limit, who, row.get("source", ""))
    except (RuntimeError, KeyError, TypeError) as error:
        return "", f"the Apify run failed ({error})"
    if not done["items"]:
        return "", f"Apify's {actor} brought back nothing ({done['status']}, ${done['usd']:.3f})"
    return text(row.get("source", actor), actor, done["items"]), ""


def status() -> int:
    """Prints whether the key is there (never the key) and the month's spend; 0 when a run could start."""
    token, values = key(), _values()
    if not token:
        print(f"missing: no Apify key in {key_path().as_posix()}")
        return 1
    open_to_others = os.name != "nt" and key_path().stat().st_mode & 0o077
    print(f"key: found in {key_path().as_posix()}" + (" (others can read it: chmod 600 it)" if open_to_others else ""))
    try:
        spent = month(token)
    except (RuntimeError, KeyError, TypeError, ValueError) as error:
        print(f"not reached: {error}")
        return 1
    print(f"this month: ${spent['used']:.2f} of ${float(values['monthly_cap_usd']):g} (search-once's cap; Apify's own "
          f"limit ${spent['limit']:g})")
    return 0


def main(arguments: list) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    one = sub.add_parser("run")
    one.add_argument("actor")
    one.add_argument("--input", required=True)
    one.add_argument("--limit", type=int, default=3)
    one.add_argument("--cap", type=float, default=0.08)
    given = parser.parse_args(arguments)
    if given.command == "status":
        return status()
    token = key()
    why = refusal(token, given.cap)
    if why:
        print(f"refused: {why}")
        return 1
    try:
        done = run(given.actor, json.loads(given.input), token, given.cap, given.limit, "manual", given.actor)
    except (RuntimeError, ValueError) as error:
        print(f"failed: {error}")
        return 1
    print(f"{done['status']}: {len(done['items'])} items, ${done['usd']:.4f}")
    for item in done["items"]:
        print(json.dumps(item, ensure_ascii=False)[:300])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
