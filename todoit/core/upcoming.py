"""What to remind about while ToDo It is closed.

``plan(service, now)`` looks two weeks ahead and returns the notifications the system should
show by itself: one per timed reminder, and one morning note a day for what is due, starting
or late. It follows the same switches as the in-app alerts (scheduler.py). Pure: it reads the
database, changes nothing and knows nothing about Windows (see todoit/winremind.py).
"""
from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta

from . import recurrence
from .service import lead_of

DAYS = 14          # after two weeks away it goes quiet instead of nagging
MORNING = time(9, 0)
MAX_LINES = 3


def _every_day(rule) -> bool:
    """Daily and every-weekday repeats would fill every morning note, so they stay out of it."""
    if not rule:
        return False
    r = recurrence.normalize(rule)
    return r["freq"] == "daily" or (r["freq"] == "weekly" and r.get("interval", 1) == 1
                                    and len(r.get("byweekday") or []) >= 5)


def plan(service, now: datetime, seen_today: bool = True) -> list[dict]:
    """[{"at": datetime, "title", "body", "id", "occ"}], soonest first. ``seen_today``: the person has
    already looked at ToDo It today, so today's morning note would only repeat what they saw."""
    get = service._get
    if not get("notify_windows", True):
        return []
    on = {k: get(f"notify_{k}", True) for k in ("start", "due", "late")}
    today, last = now.date(), now.date() + timedelta(days=DAYS - 1)
    samples = set((get("seed_ids", {}) or {}).get("items", []))
    info, ahead = {}, 1
    for r in service.conn.execute("SELECT * FROM items WHERE deleted_at IS NULL AND in_inbox = 0"):
        if r["id"] in samples:
            continue
        offs, lead = json.loads(r["reminders"] or "[]"), lead_of(r) or 0
        info[r["id"]] = {"offs": offs, "lead": lead, "daily": _every_day(r["rule"]),
                         "own": bool(offs) or bool(r["remind"] and r["time"]),
                         # unfinished one-offs move to the next day by themselves: never "late"
                         "stays": bool(r["rule"]) or r["kind"] == "firm",
                         "moved": not r["rule"] and r["orig_date"] is not None}
        ahead = max(ahead, lead, *offs)
    out: list[dict] = []
    notes: dict[date, list[tuple]] = {}

    def note(day: date, rank: int, text: str, o: dict) -> None:
        if today <= day <= last:
            notes.setdefault(day, []).append((rank, text, o["id"], o["occ"]))

    rng = service._range(today - timedelta(days=1), last + timedelta(days=ahead), ids=list(info))
    for iso, items in rng.items():
        due = date.fromisoformat(iso)
        for o in items:
            if o["done"]:
                continue
            i, name = info[o["id"]], o["title"]
            if o["remind"] and o["time"] and today <= due <= last:
                at = datetime.combine(due, time(*(int(x) for x in o["time"].split(":"))))
                if at > now:
                    out.append({"at": at, "title": name, "body": f"Now · {at.strftime('%I:%M %p').lstrip('0')}",
                                "id": o["id"], "occ": o["occ"]})
            if i["daily"]:
                continue
            if not i["moved"]:
                for x in i["offs"]:
                    note(due - timedelta(days=x), 1 if x == 0 else 2,
                         f"{'Due today' if x == 0 else 'Due tomorrow' if x == 1 else f'Due in {x} days'}: {name}", o)
            if on["due"] and not i["own"]:
                note(due, 1, f"Due today: {name}", o)
                note(due - timedelta(days=1), 2, f"Due tomorrow: {name}", o)
            if on["start"] and i["lead"]:
                note(due - timedelta(days=i["lead"]), 3, f"Start today: {name}", o)
            if on["late"] and i["stays"]:
                note(due + timedelta(days=1), 0, f"Past due: {name}", o)
    for day, lines in notes.items():
        at = datetime.combine(day, MORNING)
        if at <= now or (day == today and seen_today):
            continue
        lines.sort(key=lambda x: (x[0], x[1].lower()))
        if len(lines) == 1:
            _, text, iid, occ = lines[0]
            out.append({"at": at, "title": text, "body": "", "id": iid, "occ": occ})
        else:
            more = len(lines) - MAX_LINES
            body = [x[1] for x in lines[:MAX_LINES]] + ([f"and {more} more"] if more > 0 else [])
            out.append({"at": at, "title": f"{len(lines)} things on your list", "body": "\n".join(body),
                        "id": None, "occ": None})
    return sorted(out, key=lambda x: (x["at"], x["title"]))
