"""On-device learning from the user's own history. Nothing leaves the PC.

* ``categorize``: multinomial naive Bayes over title words, trained on the
  user's items, with a built-in seed vocabulary as a prior (works on day one).
* ``insights``: honest aggregates of real completions.
* ``suggestions``: at most 2, only with enough evidence; otherwise [].

Every number shown to the user is computed from the database. Nothing is made up.
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from statistics import median
from typing import Any

from . import db, recurrence

DEFAULT_CATEGORY = "Focus"
CATEGORIES = ["Focus", "Health", "Home", "Money", "People", "Errand"]
WEEKDAY_NAMES = recurrence.WEEKDAY_NAMES

# Evidence thresholds.
MIN_CATEGORY_COMPLETIONS = 8   # before we claim "you usually do X at/on ..."
MIN_HOUR_DIFF = 2.0            # hours between habit and plan before suggesting a move
MIN_BEST_DAY_COMPLETIONS = 5   # before naming a best weekday
HEATMAP_DAYS = 182

SEED_VOCAB: dict[str, str] = {
    "Money": "pay rent bill bills budget bank tax taxes invoice insurance save savings transfer "
             "mortgage loan credit card refund subscription venmo paypal expenses salary payroll "
             "finance finances accountant receipt deposit utilities cancel",
    "People": "call mom dad mum text birthday dinner meet coffee friend friends family sister "
              "brother wife husband partner kids grandma grandpa visit party wedding thank gift "
              "lunch catch up anniversary neighbor",
    "Health": "gym run walk doctor dentist workout yoga meds medicine pills vitamins therapy "
              "appointment checkup swim bike stretch sleep hike physio prescription meditate "
              "steps exercise",
    "Errand": "buy pick grocery groceries store shop shopping post office mail package return "
              "drop car wash gas fuel cleaning hardware order renew passport license dmv pharmacy "
              "milk eggs bread",
    "Home": "clean laundry fix dishes vacuum trash garbage cook meal prep kitchen bathroom garden "
            "plants water mow repair organize declutter bed sheets furniture lawn",
    "Focus": "write draft report review plan proposal project study read research code design "
             "presentation slides meeting prepare finish learn homework essay deck spec analyze "
             "email client work",
}
SEED_WEIGHT = 1.0       # pseudo-count per seed word
SEED_DOCS = 5.0         # pseudo-documents per seed category (class prior)
ALPHA = 0.5             # Laplace smoothing

STOPWORDS = set(
    "a an the to for of and or in on at by with my me i up get go do it this that is be from "
    "some new our your".split()
)
_TOKEN_RE = re.compile(r"[a-z0-9']+")


def _stem(tok: str) -> str:
    if len(tok) > 4 and tok.endswith("ies"):
        return tok[:-3] + "y"
    if len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
        return tok[:-1]
    return tok


def tokenize(text: str) -> list[str]:
    toks = _TOKEN_RE.findall((text or "").lower())
    return [_stem(t.strip("'")) for t in toks if t.strip("'") and t not in STOPWORDS]


def _seed_ids(conn: sqlite3.Connection | None) -> set[str]:
    if conn is None:
        return set()
    ids = db.get_setting(conn, "seed_ids", {}) or {}
    return set(ids.get("items", []))


@dataclass
class _Model:
    counts: dict[str, Counter]
    totals: dict[str, float]
    docs: dict[str, float]
    vocab: set[str]


_cache: dict[int, tuple[Any, _Model]] = {}


def _train(conn: sqlite3.Connection | None) -> _Model:
    counts: dict[str, Counter] = defaultdict(Counter)
    docs: dict[str, float] = defaultdict(float)
    for cat, words in SEED_VOCAB.items():
        for w in tokenize(words):
            counts[cat][w] += SEED_WEIGHT
        docs[cat] += SEED_DOCS
    if conn is not None:
        seed = _seed_ids(conn)
        for row in conn.execute(
            "SELECT id, title, category FROM items WHERE deleted_at IS NULL AND category IS NOT NULL"
        ):
            if row["id"] in seed:
                continue
            toks = tokenize(row["title"])
            if not toks:
                continue
            for t in toks:
                counts[row["category"]][t] += 1
            docs[row["category"]] += 1
    totals = {c: float(sum(v.values())) for c, v in counts.items()}
    vocab = set()
    for v in counts.values():
        vocab.update(v)
    return _Model(dict(counts), totals, dict(docs), vocab)


def _model(conn: sqlite3.Connection | None) -> _Model:
    if conn is None:
        key, sig = 0, None
    else:
        key = id(conn)
        row = conn.execute(
            "SELECT COUNT(*), MAX(updated_at), (SELECT value FROM settings WHERE key='seed_ids') "
            "FROM items"
        ).fetchone()
        sig = tuple(row)
    hit = _cache.get(key)
    if hit is not None and hit[0] == sig:
        return hit[1]
    m = _train(conn)
    _cache[key] = (sig, m)
    return m


def categorize(title: str, conn: sqlite3.Connection | None = None) -> str:
    """Most likely category for a title. "Focus" when no word is known."""
    m = _model(conn)
    toks = [t for t in tokenize(title) if t in m.vocab]
    if not toks:
        return DEFAULT_CATEGORY
    total_docs = sum(m.docs.values())
    v = len(m.vocab)
    best, best_score = DEFAULT_CATEGORY, -math.inf
    for cat in sorted(m.counts):
        score = math.log(m.docs.get(cat, 0.0) + 1e-9) - math.log(total_docs)
        denom = m.totals[cat] + ALPHA * v
        for t in toks:
            score += math.log((m.counts[cat].get(t, 0.0) + ALPHA) / denom)
        if score > best_score:
            best, best_score = cat, score
    return best


# ---------------------------------------------------------------- completions

@dataclass
class Completion:
    item_id: str
    category: str
    done_at: datetime
    planned: date | None
    on_time: bool | None   # None when there was no planned date
    occ: str | None = None  # occurrence date (recurring) or originally planned date (one-off)
    title: str = ""
    area: str = "personal"


def completion_records(conn: sqlite3.Connection, item_id: str | None = None,
                       area: str | None = None) -> list[Completion]:
    """Every real completion: one-offs with done_at, plus recurring completions.

    A one-off's planned date is its original date (``orig_date``) when the daily
    rollover carried it forward, so rolled-over work counts as late."""
    out: list[Completion] = []
    where, params = "", []
    if item_id is not None:
        where += " AND i.id = ?"
        params.append(item_id)
    if area:
        where += " AND i.area = ?"
        params.append(area)
    for r in conn.execute(
        "SELECT i.id, i.title, i.category, i.date, i.orig_date, i.done_at, i.rolled, i.area FROM items i "
        "WHERE i.rule IS NULL AND i.done_at IS NOT NULL" + where, params
    ):
        done = datetime.fromisoformat(r["done_at"])
        planned = recurrence.to_date(r["orig_date"] or r["date"])
        if planned is None:
            on_time = None
        else:
            on_time = done.date() <= planned and not (r["rolled"] and r["orig_date"] is None)
        out.append(Completion(r["id"], r["category"], done, planned, on_time,
                              planned.isoformat() if planned else None, r["title"], r["area"]))
    for r in conn.execute(
        "SELECT c.item_id, c.occ_date, c.done_at, i.category, i.title, i.area, o.new_date "
        "FROM completions c JOIN items i ON i.id = c.item_id "
        "LEFT JOIN overrides o ON o.item_id = c.item_id AND o.occ_date = c.occ_date WHERE 1=1" + where,
        params,
    ):
        done = datetime.fromisoformat(r["done_at"])
        planned = recurrence.to_date(r["new_date"] or r["occ_date"])
        out.append(Completion(r["item_id"], r["category"], done, planned, done.date() <= planned,
                              r["occ_date"], r["title"], r["area"]))
    return out


def daily_counts(conn: sqlite3.Connection, area: str | None = None) -> Counter:
    return Counter(c.done_at.date() for c in completion_records(conn, area=area))


def category_noun(category: str) -> str:
    return {"Errand": "errands"}.get(category, f"{category.lower()} tasks")


def _plural(n: int, word: str, plural: str | None = None) -> str:
    return f"{n} {word if n == 1 else (plural or word + 's')}"


def insights(conn: sqlite3.Connection, today: date, area: str | None = None) -> dict:
    recs = completion_records(conn, area=area)
    by_day = Counter(c.done_at.date() for c in recs)
    heatmap = [by_day.get(today - timedelta(days=HEATMAP_DAYS - 1 - i), 0) for i in range(HEATMAP_DAYS)]
    hours = [0] * 24
    for c in recs:
        hours[c.done_at.hour] += 1
    dated = [c for c in recs if c.on_time is not None]
    on_time_pct = round(100 * sum(1 for c in dated if c.on_time) / len(dated)) if dated else None
    best_day = None
    if len(recs) >= MIN_BEST_DAY_COMPLETIONS:
        wd = Counter(c.done_at.weekday() for c in recs)
        best = max(range(7), key=lambda d: (wd.get(d, 0), -d))
        best_day = WEEKDAY_NAMES[best]
    longest = run = 0
    prev: date | None = None
    for d in sorted(by_day):
        run = run + 1 if prev is not None and d - prev == timedelta(days=1) else 1
        longest = max(longest, run)
        prev = d
    return {
        "completed": len(recs),
        "on_time_pct": on_time_pct,
        "best_day": best_day,
        "longest_streak": longest,
        "heatmap": heatmap,
        "hours": hours,
    }


# ---------------------------------------------------------------- suggestions

def day_label(d: date, today: date) -> str:
    delta = (d - today).days
    if delta == 0:
        return "Today"
    if delta == 1:
        return "Tomorrow"
    if 1 < delta < 7:
        return WEEKDAY_NAMES[d.weekday()]
    return f"{recurrence.MONTH_SHORT[d.month - 1]} {d.day}"


def _fmt_hour(h: float) -> str:
    hh = int(h) % 24
    mm = int(round((h - int(h)) * 60))
    suffix = "AM" if hh < 12 else "PM"
    h12 = hh % 12 or 12
    return f"{h12}:{mm:02d} {suffix}" if mm else f"{h12} {suffix}"


def _oneoff_load(conn: sqlite3.Connection, start: date, days: int) -> dict[date, int]:
    end = start + timedelta(days=days - 1)
    load = {start + timedelta(days=i): 0 for i in range(days)}
    for r in conn.execute(
        "SELECT date, COUNT(*) n FROM items WHERE deleted_at IS NULL AND in_inbox = 0 "
        "AND rule IS NULL AND done_at IS NULL AND date BETWEEN ? AND ? GROUP BY date",
        (start.isoformat(), end.isoformat()),
    ):
        load[date.fromisoformat(r["date"])] = r["n"]
    return load


def suggest_day(conn: sqlite3.Connection, category: str, today: date,
                load: dict[date, int] | None = None,
                recs: list[Completion] | None = None) -> dict:
    """Pick a day for an unscheduled item: {"date","label","icon","basis"}."""
    recs = completion_records(conn) if recs is None else recs
    cat_recs = [c for c in recs if c.category == category]
    if len(cat_recs) >= MIN_CATEGORY_COMPLETIONS:
        wd = Counter(c.done_at.weekday() for c in cat_recs)
        best = max(range(7), key=lambda d: (wd.get(d, 0), -d))
        d = today + timedelta(days=(best - today.weekday()) % 7)
        return {
            "date": d.isoformat(),
            "label": day_label(d, today),
            "icon": "ti-calendar-event",
            "basis": f"Based on {len(cat_recs)} completed {category_noun(category)}",
        }
    load = load if load is not None else _oneoff_load(conn, today, 7)
    days = sorted(d for d in load if d >= today)[:7] or [today]
    d = min(days, key=lambda x: (load.get(x, 0), x))
    return {
        "date": d.isoformat(),
        "label": day_label(d, today),
        "icon": "ti-calendar",
        "basis": "Based on how full your next 7 days are",
    }


def suggestions(conn: sqlite3.Connection, today: date, now_hour: float | None = None,
                load: dict[date, int] | None = None) -> list[dict]:
    """Up to 2 suggestions, each backed by real data. [] when evidence is thin."""
    out: list[dict] = []
    recs = completion_records(conn)

    # 1) Timing: a category's typical completion hour vs. a task planned today.
    hours_by_cat: dict[str, list[float]] = defaultdict(list)
    for c in recs:
        hours_by_cat[c.category].append(c.done_at.hour + c.done_at.minute / 60)
    rows = conn.execute(
        "SELECT id, title, category, time FROM items WHERE deleted_at IS NULL AND in_inbox = 0 "
        "AND rule IS NULL AND done_at IS NULL AND date = ? AND time IS NOT NULL ORDER BY time",
        (today.isoformat(),),
    ).fetchall()
    for r in rows:
        hrs = hours_by_cat.get(r["category"], [])
        if len(hrs) < MIN_CATEGORY_COMPLETIONS:
            continue
        typical = int(round(median(hrs))) % 24
        hh, mm = (int(x) for x in r["time"].split(":"))
        planned = hh + mm / 60
        if abs(planned - typical) < MIN_HOUR_DIFF:
            continue
        if now_hour is not None and typical <= now_hour:
            continue  # don't suggest a time that has already passed today
        noun = category_noun(r["category"])
        out.append({
            "id": f"time:{r['id']}:{today.isoformat()}",
            "title": f"Move “{r['title']}” to {_fmt_hour(typical)}?",
            "body": f"You usually finish {noun} around {_fmt_hour(typical)}. "
                    f"It's planned for {_fmt_hour(planned)} today.",
            "action": {"method": "task.update",
                       "payload": {"id": r["id"], "fields": {"time": f"{typical:02d}:00"}}},
            "basis": f"Based on {len(hrs)} completed {noun}",
        })
        break

    # 2) Inbox: suggest a day for the oldest captured item.
    row = conn.execute(
        "SELECT id, title, category, date, created_at FROM items "
        "WHERE deleted_at IS NULL AND in_inbox = 1 ORDER BY created_at, sort LIMIT 1"
    ).fetchone()
    if row is not None:
        if row["date"]:
            d = date.fromisoformat(row["date"])
            label = day_label(d, today)
            basis = f"You said {label.lower() if label in ('Today', 'Tomorrow') else label} when you captured it"
        else:
            s = suggest_day(conn, row["category"], today, load, recs)
            label, basis = s["label"], s["basis"]
        waited = (today - datetime.fromisoformat(row["created_at"]).date()).days
        body = ("Captured today." if waited <= 0
                else f"It has been in your inbox for {_plural(waited, 'day')}.")
        out.append({
            "id": f"inbox:{row['id']}",
            "title": f"Plan “{row['title']}” for {label}",
            "body": body,
            "action": {"method": "inbox.accept", "payload": {"id": row["id"]}},
            "basis": basis,
        })
    return out[:2]
