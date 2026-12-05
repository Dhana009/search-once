"""When an automation is due (design automations.md, section 1): all the schedule's logic, in one place.

An automation is due when one of its times has passed since its last run: a time missed while the computer was off
runs once when it is back, never once per missed time. Times are the computer's own clock (local time), as the person
wrote them in the brief's When part; a time with days runs only on those days.
"""

import datetime

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
LOOK_DAYS = 8  # far enough back and ahead to cover a weekly time


def _slots(times: list, first: datetime.date, last: datetime.date) -> list:
    """Every time of the brief's When part from day first to day last, in order."""
    found, day = [], first
    while day <= last:
        for one in times:
            if not one["days"] or DAYS[day.weekday()] in one["days"]:
                found.append(datetime.datetime.combine(day, datetime.time(one["hour"], one["minute"])))
        day += datetime.timedelta(days=1)
    return sorted(found)


def due(times: list, since: datetime.datetime, now: datetime.datetime) -> datetime.datetime:
    """The latest time passed after since and by now (the one a run now stands for), or None when none is due."""
    first = max(since.date(), (now - datetime.timedelta(days=LOOK_DAYS)).date())
    passed = [slot for slot in _slots(times, first, now.date()) if since < slot <= now]
    return passed[-1] if passed else None


def next_time(times: list, now: datetime.datetime) -> datetime.datetime:
    """The next time after now, or None when the brief has none."""
    ahead = [slot for slot in _slots(times, now.date(), (now + datetime.timedelta(days=LOOK_DAYS)).date())
             if slot > now]
    return ahead[0] if ahead else None
