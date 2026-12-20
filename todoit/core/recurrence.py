"""Recurrence rules -> occurrence dates.

Rule JSON: {"freq":"daily|weekly|monthly|yearly","interval":1,"byweekday":[0-6, Mon=0],
"bymonthday":[1-31 or -1 for last day],"until":"YYYY-MM-DD"|null,
"bysetpos": 1-4 or -1 (monthly only, with byweekday: "2nd Tuesday", "last Friday"),
"span_from": 0-6 (weekly only: one task worked from that weekday, due on its byweekday day)}
The anchor (dtstart) is the item's ``date``. Occurrences never precede the anchor.
A monthly day 31 (or 29/30) lands on the last day of shorter months; a yearly
Feb 29 lands on Feb 28 in non-leap years.
"""
from __future__ import annotations

import calendar
import json
from datetime import date, timedelta
from typing import Any

FREQS = ("daily", "weekly", "monthly", "yearly")
WEEKDAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
WEEKDAY_SHORT = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
MONTH_SHORT = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
WEEKDAYS_MON_FRI = [0, 1, 2, 3, 4]


def to_date(value: date | str | None) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def normalize(rule: dict | str, anchor: date | str | None = None) -> dict:
    """Return a complete, validated rule dict. With an anchor, empty weekly
    byweekday / monthly bymonthday are filled from the anchor."""
    if isinstance(rule, str):
        rule = json.loads(rule)
    if not isinstance(rule, dict):
        raise ValueError("rule must be an object")
    freq = str(rule.get("freq") or "").lower()
    if freq not in FREQS:
        raise ValueError(f"unknown recurrence freq: {freq!r}")
    try:
        interval = int(rule.get("interval") or 1)
    except (TypeError, ValueError):
        raise ValueError("interval must be an integer")
    interval = max(1, interval)
    byweekday = sorted({int(x) for x in (rule.get("byweekday") or [])})
    if any(x < 0 or x > 6 for x in byweekday):
        raise ValueError("byweekday values must be 0..6")
    bymonthday = sorted({int(x) for x in (rule.get("bymonthday") or [])})
    if any(x == 0 or x < -1 or x > 31 for x in bymonthday):
        raise ValueError("bymonthday values must be 1..31 or -1")
    until = rule.get("until") or None
    if until is not None:
        until = to_date(until).isoformat()
    setpos = rule.get("bysetpos")
    if setpos not in (None, ""):
        setpos = int(setpos)
        if setpos not in (1, 2, 3, 4, -1):
            raise ValueError("bysetpos must be 1..4 or -1")
    else:
        setpos = None
    if freq != "monthly":
        setpos = None
    span_from = rule.get("span_from")
    span_from = int(span_from) if span_from not in (None, "") and freq == "weekly" else None
    if span_from is not None and not 0 <= span_from <= 6:
        raise ValueError("span_from must be 0..6")
    anchor_d = to_date(anchor)
    if anchor_d is not None:
        if freq == "weekly" and not byweekday:
            byweekday = [anchor_d.weekday()]
        if freq == "monthly" and setpos is not None and not byweekday:
            byweekday = [anchor_d.weekday()]
        if freq == "monthly" and not bymonthday and setpos is None:
            bymonthday = [anchor_d.day]
    out = {
        "freq": freq,
        "interval": interval,
        "byweekday": byweekday,
        "bymonthday": [] if setpos is not None else bymonthday,
        "until": until,
    }
    if setpos is not None:
        out["bysetpos"] = setpos
    if span_from is not None:
        out["span_from"] = span_from
    return out


def nth_weekday(year: int, month: int, weekday: int, n: int) -> date | None:
    """The nth (1-4) or last (-1) given weekday of a month."""
    if n == -1:
        d = date(year, month, calendar.monthrange(year, month)[1])
        return d - timedelta(days=(d.weekday() - weekday) % 7)
    first = date(year, month, 1)
    d = first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))
    return d if d.month == month else None


def _clamp_day(year: int, month: int, day: int) -> date:
    last = calendar.monthrange(year, month)[1]
    if day < 0:
        day = last + day + 1
    return date(year, month, min(max(day, 1), last))


def _ceil_to_multiple(value: int, n: int) -> int:
    if value <= 0:
        return 0
    return -(-value // n) * n


def occurrences(rule: dict | str, anchor: date | str, start: date | str, end: date | str) -> list[date]:
    """All occurrence dates in [start, end] (inclusive), ascending."""
    anchor_d, start_d, end_d = to_date(anchor), to_date(start), to_date(end)
    if anchor_d is None:
        return []
    r = normalize(rule, anchor_d)
    if r["until"]:
        end_d = min(end_d, to_date(r["until"]))
    lo = max(start_d, anchor_d)
    if lo > end_d:
        return []
    n = r["interval"]
    out: list[date] = []
    freq = r["freq"]

    if freq == "daily":
        k = _ceil_to_multiple((lo - anchor_d).days, n)
        d = anchor_d + timedelta(days=k)
        days = set(r["byweekday"])
        while d <= end_d:
            if not days or d.weekday() in days:
                out.append(d)
            d += timedelta(days=n)

    elif freq == "weekly":
        anchor_monday = anchor_d - timedelta(days=anchor_d.weekday())
        lo_monday = lo - timedelta(days=lo.weekday())
        k = _ceil_to_multiple((lo_monday - anchor_monday).days // 7, n)
        wk = anchor_monday + timedelta(weeks=k)
        while wk <= end_d:
            for wd in r["byweekday"]:
                d = wk + timedelta(days=wd)
                if lo <= d <= end_d:
                    out.append(d)
            wk += timedelta(weeks=n)

    elif freq == "monthly":
        a_idx = anchor_d.year * 12 + anchor_d.month - 1
        lo_idx = lo.year * 12 + lo.month - 1
        idx = a_idx + _ceil_to_multiple(lo_idx - a_idx, n)
        while True:
            y, m0 = divmod(idx, 12)
            if y > 9999 or date(y, m0 + 1, 1) > end_d:
                break
            if r.get("bysetpos") is not None:
                days_ = {nth_weekday(y, m0 + 1, wd, r["bysetpos"]) for wd in r["byweekday"]} - {None}
            else:
                days_ = {_clamp_day(y, m0 + 1, md) for md in r["bymonthday"]}
            for d in sorted(days_):
                if lo <= d <= end_d:
                    out.append(d)
            idx += n

    elif freq == "yearly":
        y = anchor_d.year + _ceil_to_multiple(lo.year - anchor_d.year, n)
        while y <= 9999 and date(y, 1, 1) <= end_d:
            d = _clamp_day(y, anchor_d.month, anchor_d.day)
            if lo <= d <= end_d:
                out.append(d)
            y += n

    return out


def default_lead(rule: dict | str | None) -> int | None:
    """Start-work days when none was chosen: about one cycle ahead, so the work shows up with time to do it.
    Weekly -> a week before, every 2 weeks -> 2 weeks, monthly / quarterly / yearly -> a month,
    several days a week -> the gap between them, daily -> on the day."""
    if not rule:
        return None
    r = normalize(rule)
    n, f = r["interval"], r["freq"]
    if f == "daily":
        return 0 if r["byweekday"] else n - 1
    if f == "weekly":
        if r.get("span_from") is not None:
            return (r["byweekday"][0] - r["span_from"]) % 7
        days = r["byweekday"]
        if len(days) <= 1:
            return 7 * n
        gap = min(((days[(i + 1) % len(days)] - d) % 7) or 7 for i, d in enumerate(days))
        return 0 if gap <= 1 else gap
    if f == "monthly":
        return 14 if len(r["bymonthday"]) > 1 or len(r["byweekday"]) > 1 else 30
    return 30


def is_occurrence(rule: dict | str, anchor: date | str, day: date | str) -> bool:
    d = to_date(day)
    return bool(occurrences(rule, anchor, d, d))


def next_occurrence(rule: dict | str, anchor: date | str, on_or_after: date | str) -> date | None:
    start = to_date(on_or_after)
    a = to_date(anchor)
    if a is not None and a > start:
        start = a
    # Weekly/daily: a year is plenty; monthly/yearly with big intervals: widen.
    for span in (400, 4000, 40000):
        found = occurrences(rule, anchor, start, start + timedelta(days=span))
        if found:
            return found[0]
    return None


def _ordinal(n: int) -> str:
    if n == -1:
        return "last day"
    if 10 <= n % 100 <= 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _join(parts: list[str]) -> str:
    if len(parts) <= 1:
        return "".join(parts)
    return ", ".join(parts[:-1]) + " and " + parts[-1]


def _days_text(days: list[int]) -> str:
    if len(days) == 1:
        return WEEKDAY_NAMES[days[0]]
    return ", ".join(WEEKDAY_SHORT[d] for d in days)


def describe(rule: dict | str | None) -> str | None:
    """Human text: "Every Wednesday", "Every day", "Monthly on the 1st",
    "Every 2 weeks on Mon, Thu"."""
    if not rule:
        return None
    r = normalize(rule)
    n = r["interval"]
    freq = r["freq"]
    days = r["byweekday"]
    text: str
    if freq == "daily" and days and len(days) < 7:
        # A day filter on a daily rule behaves like a weekly rule on those days.
        freq = "weekly"
    if freq == "daily":
        text = "Every day" if n == 1 else f"Every {n} days"
    elif freq == "weekly":
        if not days:
            text = "Every week" if n == 1 else f"Every {n} weeks"
        elif n == 1:
            if days == WEEKDAYS_MON_FRI:
                text = "Every weekday"
            elif days == [5, 6]:
                text = "Every weekend"
            elif len(days) == 7:
                text = "Every day"
            else:
                text = "Every " + _days_text(days)
        else:
            text = f"Every {n} weeks on " + _days_text(days)
        if r.get("span_from") is not None and len(days) == 1:
            span = f"{WEEKDAY_SHORT[r['span_from']]}–{WEEKDAY_SHORT[days[0]]}"
            text = f"Every week, {span}" if n == 1 else f"Every {n} weeks, {span}"
    elif freq == "monthly" and r.get("bysetpos") is not None:
        pos = {1: "1st", 2: "2nd", 3: "3rd", 4: "4th", -1: "last"}[r["bysetpos"]]
        on = _join([f"{pos} {WEEKDAY_NAMES[d]}" for d in days])
        every = {1: "Monthly", 3: "Quarterly", 6: "Every 6 months"}.get(n, f"Every {n} months")
        text = f"{every} on the {on}"
    elif freq == "monthly":
        mdays = r["bymonthday"]
        if not mdays:
            text = "Every month" if n == 1 else f"Every {n} months"
        else:
            on = _join([_ordinal(d) for d in sorted(mdays, key=lambda x: 99 if x == -1 else x)])
            text = f"Monthly on the {on}" if n == 1 else f"Every {n} months on the {on}"
    else:
        text = "Every year" if n == 1 else f"Every {n} years"
    if r["until"]:
        u = to_date(r["until"])
        text += f" until {MONTH_SHORT[u.month - 1]} {u.day}"
    return text
