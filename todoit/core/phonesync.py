"""Phone sync: what the phone app sees, and what it may change. No network code lives here.

The computer stays the one source of truth. Through the person's own cloud folder
(their OneDrive app folder, or iCloud Drive) it shares two kinds of files:

* ``snapshot.json``: written by the computer. The next two weeks already worked out (repeats,
  roll-overs, overrides), the inbox, habits and the reminders to ring, so the phone never
  re-implements the planner and still works offline or while the computer is off.
* ``ops/<phone>-<time>-<n>.json``: written by the phone, one file per batch of taps
  ("add this", "done", "habit done today", "move to tomorrow"). Each phone writes only its
  own new files, so two devices never edit the same file. The computer applies them through
  the normal Service calls (so "pay rent every 1st" is parsed by the same NLP), remembers their
  ids so a batch is never applied twice, and deletes the files.
"""
from __future__ import annotations

import json
import platform
import uuid
from datetime import date, datetime, timedelta
from typing import Any

SNAPSHOT_VERSION = 1
DAYS = 14                 # how far ahead the phone can see
HABIT_DAYS = 35           # habit history on the phone (5 weeks)
NOTE_CHARS = 280          # task notes are trimmed for the phone
APPLIED_KEEP = 2000       # op ids remembered so a re-sent batch is ignored
ADVANCE_HOUR = "09:00"    # "Due in 3 days" reminders ring at this time
OPS = ("capture", "complete", "habit", "move", "accept")
MAX_TEXT = 500            # one capture
MAX_DUMP = 4000           # a brain dump (many lines, split into items on the computer)

SNAPSHOT = "snapshot.json"
HUB = "hub.json"
OPS_DIR = "ops"


def _lite(o: dict) -> dict:
    steps = o.get("steps") or []
    return {"id": o["id"], "occ": o.get("occ"), "title": o["title"], "date": o.get("date"),
            "time": o.get("time"), "done": bool(o.get("done")), "category": o.get("category"),
            "area": o.get("area") or "personal", "priority": o.get("priority") or 0,
            "overdue": bool(o.get("overdue")), "recurring": bool(o.get("recurring")),
            "rule_text": o.get("rule_text"), "kind": o.get("kind"),
            "steps_done": sum(1 for s in steps if s.get("done")), "steps_total": len(steps),
            "notes": (o.get("notes") or "")[:NOTE_CHARS]}


def _cal_lite(o: dict) -> dict:
    return {"id": o["id"], "occ": o.get("occ"), "title": o["title"], "time": o.get("time"),
            "done": bool(o.get("done")), "category": o.get("category"),
            "area": o.get("area") or "personal", "recurring": bool(o.get("recurring"))}


def _cal_window(today: date) -> tuple[date, date]:
    """The calendar on the phone: the first of this month to the end of next month."""
    start = today.replace(day=1)
    nxt = (start + timedelta(days=32)).replace(day=1)
    end = (nxt + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    return start, end


def _work_lite(c: dict) -> dict:
    return {"id": c["id"], "occ": c.get("occ"), "title": c["title"], "due": c.get("due"),
            "area": c.get("area") or "personal", "category": c.get("category"),
            "overdue": bool(c.get("overdue")), "done": bool(c.get("done")),
            "steps_done": c.get("steps_done") or 0, "steps_total": c.get("steps_total") or 0,
            "next_step": c.get("next_step")}


def _habits(service, today: date) -> list[dict]:
    out = []
    since = (today - timedelta(days=HABIT_DAYS - 1)).isoformat()
    for h in service.habits_list():
        logs = {r["date"] for r in service.conn.execute(
            "SELECT date FROM habit_logs WHERE habit_id = ? AND date >= ?", (h["id"], since))}
        days = [(today - timedelta(days=HABIT_DAYS - 1 - i)).isoformat() for i in range(HABIT_DAYS)]
        out.append({"id": h["id"], "name": h["name"], "icon": h.get("icon"), "category": h.get("category"),
                    "streak": h.get("streak", 0), "pct30": h.get("pct30", 0),
                    "done_today": today.isoformat() in logs, "log": [d in logs for d in days]})
    return out


def _reminders(days: list[dict], now: datetime, full: dict[str, list[dict]]) -> list[dict]:
    """Every alarm the phone should ring in the window: timed tasks with a reminder at their time,
    and "Due in N days" for items with advance reminders. The phone schedules these itself."""
    out: list[dict] = []
    seen: set[str] = set()
    horizon = now + timedelta(days=DAYS)
    for d in days:
        for o in full.get(d["date"], []):
            if o.get("done"):
                continue
            key_base = f"{o['id']}|{o.get('occ') or ''}"
            if o.get("remind") and o.get("time"):
                at = datetime.fromisoformat(f"{d['date']}T{o['time']}")
                if now < at <= horizon:
                    out.append({"key": key_base + "|time", "at": at.isoformat(timespec="minutes"),
                                "title": o["title"], "body": "Now" + (f" · {o['category']}" if o.get("category") else ""),
                                "area": o.get("area") or "personal"})
            for n in o.get("reminders") or []:
                try:
                    n = int(n)
                except (TypeError, ValueError):
                    continue
                due = date.fromisoformat(d["date"])
                at = datetime.fromisoformat(f"{(due - timedelta(days=n)).isoformat()}T{ADVANCE_HOUR}")
                k = f"{key_base}|{n}"
                if now < at <= horizon and k not in seen:
                    seen.add(k)
                    when = "today" if n == 0 else "tomorrow" if n == 1 else f"in {n} days"
                    out.append({"key": k, "at": at.isoformat(timespec="minutes"), "title": o["title"],
                                "body": f"Due {when}", "area": o.get("area") or "personal"})
    out.sort(key=lambda r: r["at"])
    return out


def build_snapshot(service, computer: str | None = None, app_version: str = "") -> dict:
    """Everything the phone shows, worked out on the computer."""
    now = service.now()
    today = service.today_date()
    end = today + timedelta(days=DAYS - 1)
    cal_start, cal_end = _cal_window(today)
    full = service._range(min(today, cal_start), max(end, cal_end))
    t = service.today(today.isoformat())
    days = [{"date": (today + timedelta(days=i)).isoformat()} for i in range(DAYS)]
    for d in days:
        d["items"] = [_lite(o) for o in full.get(d["date"], [])]
    try:
        lic = service.license_status()
        premium = lic.get("state") in ("active", "trial", "dev")
    except Exception:
        premium = True
    return {
        "v": SNAPSHOT_VERSION,
        "generated_at": now.isoformat(timespec="seconds"),
        "today": today.isoformat(),
        "computer": computer or platform.node() or "your computer",
        "app_version": app_version,
        "premium": premium,
        "days": days,
        "work": [_work_lite(c) for c in t.get("work") or []],
        "past_due": [_work_lite(c) for c in t.get("past_due") or []],
        "inbox": [{"id": i["id"], "title": i["title"], "category": i.get("category"),
                   "suggestion": {"date": (i.get("suggestion") or {}).get("date"),
                                  "label": (i.get("suggestion") or {}).get("label")}}
                  for i in service.inbox_list()],
        "habits": _habits(service, today),
        "reminders": _reminders(days, now, full),
        "cal": {"start": cal_start.isoformat(), "end": cal_end.isoformat(),
                "days": {d: [_cal_lite(o) for o in items] for d, items in sorted(full.items())
                         if cal_start.isoformat() <= d <= cal_end.isoformat() and items}},
    }


def snapshot_key(snap: dict) -> str:
    """What changed for the phone (generated_at aside): used to skip uploading the same thing twice."""
    return json.dumps({k: v for k, v in snap.items() if k != "generated_at"}, sort_keys=True, default=str)


# ------------------------------------------------------------------ ops from the phone
def _applied(service) -> list[str]:
    v = service.settings_get("phone_applied")
    return list(v) if isinstance(v, list) else []


def _apply_one(service, op: dict) -> Any:
    kind = op.get("op")
    if kind == "capture":
        dump = bool(op.get("split"))       # brain dump: every line or list piece is its own item
        text = str(op.get("text") or "").strip()[:MAX_DUMP if dump else MAX_TEXT]
        if not text:
            raise ValueError("empty capture")
        return service.capture(text, split=True) if dump else service.capture(text)
    if kind == "complete":
        return service.task_complete(str(op["id"]), op.get("occ"), bool(op.get("done", True)))
    if kind == "habit":
        d = str(op.get("date") or service.today_date().isoformat())
        on = bool(op.get("on", True))
        has = service.conn.execute("SELECT 1 FROM habit_logs WHERE habit_id = ? AND date = ?",
                                   (str(op["id"]), d)).fetchone() is not None
        return service.habits_toggle(str(op["id"]), d) if has != on else None   # set, not flip: safe to resend
    if kind == "move":
        return service.task_move(str(op["id"]), op.get("occ"), str(op["to"]))
    if kind == "accept":
        return service.inbox_accept(str(op["id"]))
    raise ValueError(f"unknown phone action: {kind!r}")


def apply_ops(service, batches: list[dict]) -> dict:
    """Apply batches of phone actions in time order. Returns counts plus the batch names that
    are finished (applied, or not applicable any more) so the caller can delete their files."""
    applied = _applied(service)
    seen = set(applied)
    ops: list[tuple[str, dict]] = []
    finished: list[str] = []
    for b in batches:
        name = b.get("name") or ""
        body = b.get("body")
        if not isinstance(body, dict) or not isinstance(body.get("ops"), list):
            finished.append(name)      # unreadable: never block the queue on it
            continue
        for op in body["ops"]:
            if isinstance(op, dict):
                ops.append((name, op))
        finished.append(name)
    ops.sort(key=lambda x: str(x[1].get("ts") or ""))
    done = failed = skipped = 0
    for _, op in ops:
        oid = str(op.get("oid") or "")   # the action's own id; "id" is the task or habit
        if not oid or oid in seen:
            skipped += 1
            continue
        try:
            _apply_one(service, op)
            done += 1
        except Exception:
            failed += 1          # a task deleted on the computer meanwhile, etc.: drop it
        seen.add(oid)
        applied.append(oid)
    if done or failed:
        service.settings_set("phone_applied", applied[-APPLIED_KEEP:])
    return {"applied": done, "failed": failed, "skipped": skipped, "finished": finished}


def new_op(kind: str, **fields: Any) -> dict:
    """An op as the phone writes it (used by tests and the demo)."""
    if kind not in OPS:
        raise ValueError(kind)
    return {**fields, "oid": uuid.uuid4().hex, "ts": datetime.now().isoformat(timespec="seconds"), "op": kind}
