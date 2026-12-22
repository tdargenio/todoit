"""Natural-language capture parsing, fully local.

parse("call mom tomorrow 6pm", now) ->
  {"title":"Call mom","date":"2026-12-17","time":"18:00","rule":None,
   "category":"People","remind":False,"priority":0,"chips":[...]}
"""
from __future__ import annotations

import re
import sqlite3
from datetime import date, datetime, timedelta

from . import learn, recurrence

_DAY_FULL = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
}
_DAY_ABBR = {
    "mon": 0, "tue": 1, "tues": 1, "wed": 2, "thu": 3, "thur": 3, "thurs": 3,
    "fri": 4, "sat": 5, "sun": 6,
}
_DAY_ANY = {**_DAY_FULL, **_DAY_ABBR}
_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7,
    "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8, "sep": 9,
    "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}
_NUM_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
              "seven": 7, "eight": 8, "nine": 9, "ten": 10}


def _alt(words) -> str:
    return "(?:" + "|".join(sorted(words, key=len, reverse=True)) + ")"


DAY_FULL_RE = _alt(_DAY_FULL)
DAY_ANY_RE = _alt(_DAY_ANY)
MONTH_RE = _alt(_MONTHS)
_DAY_ITEM = DAY_ANY_RE + r"s?"
DAYLIST_RE = _DAY_ITEM + r"(?:\s*(?:,|and|&|\+|/)\s*(?:and\s+)?" + _DAY_ITEM + r")*"
ORD_RE = r"\d{1,2}(?:st|nd|rd|th)"
ORDLIST_RE = ORD_RE + r"(?:\s*(?:,|and|&)\s*(?:and\s+)?" + ORD_RE + r")*"
_NUM_RE = r"(\d+|" + _alt(_NUM_WORDS) + r")"

CATEGORY_KEYWORDS: list[tuple[str, str]] = [
    ("Money", r"rent|pay|paid|bills?|budget|bank|tax(?:es)?|invoices?|insurance|save|savings|"
              r"mortgage|loan|refund|subscriptions?|venmo|paypal|expenses?|salary|deposit"),
    ("People", r"call|text|mom|dad|mum|birthday|dinner with|lunch with|coffee with|friends?|family|"
               r"wife|husband|grandma|grandpa|sister|brother|date night|visit|anniversary"),
    ("Health", r"gym|run|running|jog|walk|doctor|dentist|workout|yoga|meds|medicine|pills|vitamins|"
               r"therapy|physio|swim|hike|stretch|meditate"),
    ("Errand", r"buy|pick up|grocery|groceries|store|shop|shopping|post office|mail|package|"
               r"return|drop off|pharmacy|car wash|gas|renew|passport"),
    ("Home", r"clean|laundry|fix|dishes|vacuum|trash|garbage|cook|meal prep|kitchen|garden|"
             r"water the plants|plants|mow|repair|organi[sz]e|declutter"),
    ("Focus", r"write|draft|report|study|proposal|project|presentation|slides|research|homework|essay"),
]
_CATEGORY_RES = [(c, re.compile(r"\b(?:" + p + r")\b")) for c, p in CATEGORY_KEYWORDS]
KNOWN_CATEGORIES = [c for c, _ in CATEGORY_KEYWORDS]

# Conservative: only clear signals mark something as work.
WORK_KEYWORDS_RE = re.compile(
    r"\b(?:clients?|filings?|reports?|meetings?|standup|stand-up|quarterly|deadline|office|"
    r"coworkers?|colleagues?|payroll|timesheets?)\b")

_TRIM_WORDS = {"on", "at", "by", "in", "every", "for", "the", "and", "to", "@", "due", "starting",
               "from", "of", "each"}


class _Text:
    """Original text plus a lowercase working copy; removed spans become spaces."""

    def __init__(self, text: str):
        self.orig = list(text)
        self.low = text.lower()

    def take(self, pattern: str) -> re.Match | None:
        m = re.search(pattern, self.low)
        if m:
            self.blank(m.start(), m.end())
        return m

    def take_all(self, pattern: str) -> int:
        n = 0
        while self.take(pattern):
            n += 1
        return n

    def blank(self, a: int, b: int) -> None:
        self.low = self.low[:a] + " " * (b - a) + self.low[b:]
        for i in range(a, b):
            self.orig[i] = " "

    def remaining(self) -> str:
        return "".join(self.orig)


def _days_from_list(s: str) -> list[int]:
    out = []
    for tok in re.findall(r"[a-z]+", s):
        tok = tok[:-1] if tok.endswith("s") and tok[:-1] in _DAY_ANY else tok
        if tok in _DAY_ANY:
            out.append(_DAY_ANY[tok])
    return sorted(set(out))


def _num(s: str) -> int:
    return int(s) if s.isdigit() else _NUM_WORDS[s]


def _rule(freq: str, interval: int = 1, byweekday=None, bymonthday=None) -> dict:
    return {"freq": freq, "interval": max(1, interval), "byweekday": list(byweekday or []),
            "bymonthday": list(bymonthday or []), "until": None}


_POS_WORDS = {"first": 1, "1st": 1, "second": 2, "2nd": 2, "third": 3, "3rd": 3, "fourth": 4, "4th": 4, "last": -1}
_POS_RE = r"(first|1st|second|2nd|third|3rd|fourth|4th|last)"


def _months_every(t: _Text) -> int | None:
    """quarterly / every quarter -> 3, semiannually / twice a year -> 6, monthly -> 1."""
    if t.take(r"\b(?:quarterly|every\s+quarter|each\s+quarter|every\s+3\s+months)\b"):
        return 3
    if t.take(r"\b(?:semi-?annually|semi-?annual|twice\s+a\s+year|every\s+6\s+months)\b"):
        return 6
    if t.take(r"\b(?:monthly|every\s+month|each\s+month)\b"):
        return 1
    return None


def _parse_recurrence(t: _Text) -> dict | None:
    # "every mon-wed", "every tue through thu", "mon to fri": each day in the range
    m = t.take(r"\b(?:every|each|on)\s+(" + DAY_ANY_RE + r")s?\s*(?:-|–|to|through|thru)\s*(" + DAY_ANY_RE + r")s?\b")
    if m:
        a, b = _DAY_ANY[m.group(1)], _DAY_ANY[m.group(2)]
        days = [(a + i) % 7 for i in range((b - a) % 7 + 1)]
        return _rule("weekly", 1, sorted(days))
    # "every 2nd tuesday", "the last friday of the month", "first monday of each quarter"
    m = t.take(r"\b(?:(?:every|each|on)\s+)?(?:the\s+)?" + _POS_RE + r"\s+(" + DAY_ANY_RE + r")s?"
               r"(?:\s+of\s+(?:the|each|every)\s+(month|quarter))?\b")
    if m and (m.group(3) or re.search(r"\b(every|each)\b", m.group(0)) or re.search(
            r"\b(?:quarterly|monthly|every\s+(?:month|quarter)|semi-?annual)", t.low)):
        n = 3 if m.group(3) == "quarter" else (_months_every(t) or 1)
        r = _rule("monthly", n, [_DAY_ANY[m.group(2)]])
        r["bysetpos"] = _POS_WORDS[m.group(1)]
        return r
    elif m:  # "the 2nd tuesday" alone is a date, not a repeat: put it back
        t.low = t.low[:m.start()] + m.group(0) + t.low[m.end():]
    # "monthly on the last day", "on the last day of every month", "last business day" stays a date
    m = t.take(r"\b(?:(?:monthly|every\s+month|each\s+month)\s+on\s+the\s+last\s+day|"
               r"(?:on\s+)?the\s+last\s+day\s+of\s+(?:every|each)\s+month)\b")
    if m:
        return _rule("monthly", 1, bymonthday=[-1])
    # "the 20th quarterly", "quarterly on the 15th", "due the 20th every quarter"
    if re.search(r"\b(?:quarterly|every\s+quarter|each\s+quarter|semi-?annual|twice\s+a\s+year)", t.low):
        n = _months_every(t)
        while _months_every(t):  # "quarterly taxes every 3 months": say it once, use it once
            pass
        md = t.take(r"\b(?:on\s+)?(?:the\s+)?(" + ORD_RE + r"|last\s+day)\b")
        day = None if md is None else (-1 if md.group(1).startswith("last") else int(re.match(r"\d+", md.group(1)).group()))
        return _rule("monthly", n, bymonthday=[day] if day else [])
    # "every other thursday", "biweekly on friday", "fortnightly": every two weeks
    m = t.take(r"\b(?:every\s+other|every\s+second|bi-?weekly(?:\s+on)?|fortnightly(?:\s+on)?)\s+(" + DAYLIST_RE + r")\b")
    if m:
        return _rule("weekly", 2, _days_from_list(m.group(1)))
    if t.take(r"\b(?:bi-?weekly|fortnightly)\b"):
        return _rule("weekly", 2)
    m = t.take(r"\bevery\s+(\d+|other)\s+weeks?(?:\s+on\s+(" + DAYLIST_RE + r"))?\b")
    if m:
        n = 2 if m.group(1) == "other" else int(m.group(1))
        return _rule("weekly", n, _days_from_list(m.group(2) or ""))
    m = t.take(r"\bevery\s+(\d+|other)\s+(day|month|year)s?\b")
    if m:
        n = 2 if m.group(1) == "other" else int(m.group(1))
        return _rule({"day": "daily", "month": "monthly", "year": "yearly"}[m.group(2)], n)
    if t.take(r"\b(?:every\s+weekdays?|on\s+weekdays|weekdays)\b"):
        return _rule("weekly", 1, [0, 1, 2, 3, 4])
    if t.take(r"\b(?:every\s+weekends?|on\s+weekends)\b"):
        return _rule("weekly", 1, [5, 6])
    if t.take(r"\b(?:every\s*day|daily|each\s+day)\b"):
        return _rule("daily")
    m = t.take(r"\b(?:every|each)\s+(" + DAYLIST_RE + r")\b")
    if m:
        return _rule("weekly", 1, _days_from_list(m.group(1)))
    m = t.take(r"\bon\s+(" + DAY_FULL_RE + r"s(?:\s*(?:,|and|&)\s*(?:and\s+)?" + DAY_FULL_RE + r"s)*)\b")
    if m:
        return _rule("weekly", 1, _days_from_list(m.group(1)))
    if t.take(r"\b(?:every\s+week|each\s+week|weekly)\b"):
        return _rule("weekly")
    m = t.take(r"\b(?:every|each)\s+last\s+day(?:\s+of\s+(?:the|each|every)\s+month)?\b")
    if m:
        return _rule("monthly", 1, bymonthday=[-1])
    m = t.take(r"\b(?:every|each)\s+(?:month\s+on\s+the\s+)?(" + ORDLIST_RE + r")"
               r"(?:\s+of\s+(?:the|each|every)\s+month)?\b")
    if m:
        days = sorted({int(x) for x in re.findall(r"\d+", m.group(1)) if 1 <= int(x) <= 31})
        if days:
            return _rule("monthly", 1, bymonthday=days)
    m = t.take(r"\bon\s+the\s+(" + ORDLIST_RE + r")\s+of\s+(?:every|each)\s+month\b")
    if m:
        days = sorted({int(x) for x in re.findall(r"\d+", m.group(1)) if 1 <= int(x) <= 31})
        if days:
            return _rule("monthly", 1, bymonthday=days)
    if t.take(r"\b(?:every\s+month|each\s+month|monthly)\b"):
        return _rule("monthly")
    if t.take(r"\b(?:every\s+year|each\s+year|yearly|annually)\b"):
        return _rule("yearly")
    return None


def _hm(h: int, mi: int) -> str | None:
    if 0 <= h <= 23 and 0 <= mi <= 59:
        return f"{h:02d}:{mi:02d}"
    return None


def _parse_time(t: _Text) -> str | None:
    m = t.take(r"(?:\b(?:at|@)\s*|@\s*|\b)(\d{1,2})(?::(\d{2}))?\s*(a\.?m\.?|p\.?m\.?)(?![a-z])")
    if m:
        h, mi = int(m.group(1)), int(m.group(2) or 0)
        if 1 <= h <= 12:
            pm = m.group(3).startswith("p")
            h = (h % 12) + (12 if pm else 0)
            return _hm(h, mi)
    if t.take(r"\b(?:at\s+)?noon\b"):
        return "12:00"
    if t.take(r"\b(?:at\s+)?midnight\b"):
        return "00:00"
    m = t.take(r"(?:\b(?:at|@)\s*|@\s*|\b)(\d{1,2}):(\d{2})\b")
    if m:
        return _hm(int(m.group(1)), int(m.group(2)))
    m = t.take(r"(?:\bat|@)\s*(\d{1,2})\b(?!\s*(?:/|:|st\b|nd\b|rd\b|th\b|days?\b|weeks?\b|months?\b))")
    if m:
        h = int(m.group(1))
        if 1 <= h <= 6:
            h += 12  # "at 5" means 5 PM for most people
        return _hm(h, 0)
    if t.take(r"\b(?:in\s+the|this)\s+morning\b"):
        return "09:00"
    if t.take(r"\b(?:in\s+the|this)\s+afternoon\b"):
        return "15:00"
    if t.take(r"\b(?:in\s+the|this)\s+evening\b"):
        return "18:00"
    return None


def _safe_date(y: int, m: int, d: int) -> date | None:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def _future_md(today: date, month: int, day: int, year: int | None) -> date | None:
    if year is not None:
        if year < 100:
            year += 2000
        return _safe_date(year, month, day)
    d = _safe_date(today.year, month, day)
    if d is None:  # e.g. Feb 29 in a non-leap year: try the next possible year
        for y in range(today.year + 1, today.year + 9):
            d = _safe_date(y, month, day)
            if d:
                return d
        return None
    if d < today:
        d = _safe_date(today.year + 1, month, day)
        if d is None:  # Feb 29 next year doesn't exist
            for y in range(today.year + 2, today.year + 9):
                d = _safe_date(y, month, day)
                if d:
                    break
    return d


def _add_months(d: date, n: int) -> date:
    idx = d.year * 12 + d.month - 1 + n
    y, m0 = divmod(idx, 12)
    return recurrence._clamp_day(y, m0 + 1, d.day)


def _parse_date(t: _Text, today: date) -> tuple[date | None, bool]:
    """Returns (date, tonight)."""
    if t.take(r"\b(?:the\s+)?day\s+after\s+tomorrow\b"):
        return today + timedelta(days=2), False
    if t.take(r"\b(?:tomorrow|tmrw|tmr|tomorow)\b"):
        return today + timedelta(days=1), False
    if t.take(r"\btonight\b"):
        return today, True
    if t.take(r"\btoday\b"):
        return today, False
    m = t.take(r"\bin\s+" + _NUM_RE + r"\s+(days?|weeks?|months?)\b")
    if m:
        n = _num(m.group(1))
        unit = m.group(2)
        if unit.startswith("day"):
            return today + timedelta(days=n), False
        if unit.startswith("week"):
            return today + timedelta(weeks=n), False
        return _add_months(today, n), False
    if t.take(r"\bnext\s+week\b"):
        return today + timedelta(days=7 - today.weekday()), False
    if t.take(r"\bnext\s+month\b"):
        return _add_months(today.replace(day=1), 1), False
    if t.take(r"\b(?:this\s+)?weekend\b"):
        return today + timedelta(days=(5 - today.weekday()) % 7 if today.weekday() != 6 else 0), False
    # ISO 2026-12-24
    m = re.search(r"\b(?:on\s+)?(\d{4})-(\d{1,2})-(\d{1,2})\b", t.low)
    if m:
        d = _safe_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if d:
            t.blank(m.start(), m.end())
            return d, False
    # dec 24 / december 24th, 2027
    m = re.search(r"\b(?:on\s+)?(" + MONTH_RE + r")\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?\b", t.low)
    if m:
        d = _future_md(today, _MONTHS[m.group(1)], int(m.group(2)),
                       int(m.group(3)) if m.group(3) else None)
        if d:
            t.blank(m.start(), m.end())
            return d, False
    # 24 dec / 24th of december
    m = re.search(r"\b(?:on\s+)?(?:the\s+)?(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?(" + MONTH_RE + r")\b"
                  r"(?:,?\s+(\d{4}))?", t.low)
    if m:
        d = _future_md(today, _MONTHS[m.group(2)], int(m.group(1)),
                       int(m.group(3)) if m.group(3) else None)
        if d:
            t.blank(m.start(), m.end())
            return d, False
    # 12/24 or 12/24/2027 (US month/day)
    m = re.search(r"\b(?:on\s+)?(\d{1,2})/(\d{1,2})(?:/(\d{2}|\d{4}))?\b", t.low)
    if m:
        d = _future_md(today, int(m.group(1)), int(m.group(2)),
                       int(m.group(3)) if m.group(3) else None)
        if d:
            t.blank(m.start(), m.end())
            return d, False
    # weekday names: "friday", "on fri", "next tuesday", "this sat"
    m = t.take(r"\b(?:on\s+)?(next|this)\s+(" + DAY_ANY_RE + r")\b")
    if m:
        wd = _DAY_ANY[m.group(2)]
        delta = (wd - today.weekday()) % 7
        if m.group(1) == "next" and delta == 0:
            delta = 7
        return today + timedelta(days=delta), False
    m = t.take(r"\b(?:on\s+)?(" + DAY_FULL_RE + r")\b") or t.take(r"\bon\s+(" + DAY_ANY_RE + r")\b")
    if m:
        wd = _DAY_ANY[m.group(1)]
        return today + timedelta(days=(wd - today.weekday()) % 7), False
    return None, False


def _keyword_category(text: str) -> str | None:
    low = text.lower()
    best, best_n = None, 0
    for cat, rx in _CATEGORY_RES:
        n = len(rx.findall(low))
        if n > best_n:
            best, best_n = cat, n
    return best


def _clean_title(s: str) -> str:
    s = re.sub(r"\s+", " ", s).strip(" ,;:-–—.")
    words = s.split(" ") if s else []
    while words and words[-1].lower().strip(",") in _TRIM_WORDS:
        words.pop()
    while words and words[0].lower() in _TRIM_WORDS - {"the"}:
        words.pop(0)
    s = " ".join(words).strip(" ,;:-–—")
    s = re.sub(r"\s+([,.;:!?])", r"\1", s)
    return s[:1].upper() + s[1:] if s else ""


def _fmt_time(hhmm: str) -> str:
    h, m = (int(x) for x in hhmm.split(":"))
    return f"{h % 12 or 12}:{m:02d} {'AM' if h < 12 else 'PM'}"


def date_label(d: date, today: date) -> str:
    wd = recurrence.WEEKDAY_SHORT[d.weekday()]
    mon = recurrence.MONTH_SHORT[d.month - 1]
    base = f"{wd}, {mon} {d.day}" + (f", {d.year}" if d.year != today.year else "")
    delta = (d - today).days
    if delta == 0:
        return "Today"
    if delta == 1:
        return f"Tomorrow · {base}"
    return base


_BULLET = " \t-•*·–"


def split_items(text: str) -> dict:
    """Decide whether one capture holds several separate things.

    Returns {"pieces": [...], "split": bool}. "pieces" has more than one entry when the
    text *could* be split; "split" says whether splitting is the sensible default.
      - separate lines always split ("pasting a list")
      - "grocery shopping, brush teeth, clean apartment" splits (every piece reads as a task)
      - "milk, eggs, bread" can split but doesn't by default (one shopping list)
      - "pay rent Dec 18, 2026" stays whole (a comma inside a date)
    """
    text = (text or "").strip()
    lines = [ln.strip(_BULLET) for ln in text.splitlines()]
    lines = [ln for ln in lines if ln]
    if len(lines) > 1:
        return {"pieces": lines, "split": True}
    parts: list[str] = []
    for p in re.split(r"[;,]", text):
        p = p.strip(_BULLET)
        if parts and re.fullmatch(r"\d{2,4}", p):  # "Dec 18, 2026": glue the year back on
            parts[-1] += ", " + p
        elif p:
            parts.append(p)
    if len(parts) >= 2:
        m = re.match(r"(?i)^and\s+(.+)$", parts[-1])  # "a, b, and c"
        if m:
            parts[-1] = m.group(1)
        else:  # "a, b and c": split the last "and" only when both sides are real phrases
            m = re.match(r"(?i)^(.+?)\s+and\s+(.+)$", parts[-1])
            if m and len(m.group(1).split()) >= 2 and len(m.group(2).split()) >= 2:
                parts[-1:] = [m.group(1), m.group(2)]
    if len(parts) < 2:
        return {"pieces": [text] if text else [], "split": False}
    return {"pieces": parts, "split": all(len(p.split()) >= 2 for p in parts)}


def parse(text: str, now: datetime, conn: sqlite3.Connection | None = None) -> dict:
    today = now.date()
    text = text or ""
    t = _Text(text)
    remind = False
    priority = 0
    category = None

    area = None
    if t.take(r"^\s*work\s*:") or t.take(r"\b(?:for|at)\s+work\b") or t.take(r"(?:^|(?<=\s))#work\b"):
        area = "work"
    elif t.take(r"^\s*(?:personal|home)\s*:") or t.take(r"(?:^|(?<=\s))#personal\b"):
        area = "personal"
    for m in re.finditer(r"#([a-z]+)\b", t.low):
        tag = m.group(1).capitalize()
        if tag in KNOWN_CATEGORIES:  # unknown hashtags stay in the title
            category = tag
            t.blank(m.start(), m.end())
            break
    if t.take(r"\bremind\s+me(?:\s+to)?\b") or t.take(r"\bremind(?:er)?\b"):
        remind = True
    bang = t.take_all(r"!+")
    words = t.take_all(r"\b(?:urgent|asap)\b")
    if bang or words:
        priority, remind = 1, True

    rule = _parse_recurrence(t)
    time = _parse_time(t)
    d, tonight = _parse_date(t, today)
    if tonight and time is None:
        time = "20:00"

    title = _clean_title(t.remaining())
    if category is None and title:
        category = _keyword_category(title) or learn.categorize(title, conn)
    if category is None:
        category = learn.DEFAULT_CATEGORY
    if area is None:
        area = "work" if WORK_KEYWORDS_RE.search(title.lower()) else "personal"

    explicit_date = d is not None
    if rule is not None:
        anchor = d or today
        rule = recurrence.normalize(rule, anchor)
        if d is None:
            d = recurrence.next_occurrence(rule, today, today)

    chips: list[dict] = []
    if rule is not None:
        chips.append({"icon": "ti-repeat", "label": recurrence.describe(rule), "kind": "repeat"})
    if explicit_date and d is not None:
        chips.append({"icon": "ti-calendar", "label": date_label(d, today), "kind": "date"})
    if time is not None:
        chips.append({"icon": "ti-clock", "label": _fmt_time(time), "kind": "time"})
    if title:
        chips.append({"icon": "ti-tag", "label": category, "kind": "category"})
    if remind:
        chips.append({"icon": "ti-bell", "label": "Reminder on", "kind": "remind"})

    return {
        "title": title,
        "date": d.isoformat() if d else None,
        "time": time,
        "rule": rule,
        "category": category,
        "remind": remind,
        "priority": priority,
        "area": area,
        "chips": chips,
    }
