"""Daily / weekly jobs. Idempotent, never blocks, never pops anything up.

``Scheduler(service).tick(now)`` is called on app start and every 60 s. It
compares ``now`` with ``settings.last_daily_run`` / ``settings.last_weekly_run``
and runs each job at most once per calendar day / ISO week, inside one
transaction. It returns a list of events for the UI to show as toasts.
No timer is ever set days ahead, so a closed laptop simply catches up on the
next tick with a single rollover.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

import json

from . import learn
from .db import transaction
from .notify import InAppNotifier, Notifier

DAILY_KEY = "last_daily_run"
WEEKLY_KEY = "last_weekly_run"
SUMMARY_KEY = "week_summary"
TIMED_GRACE_MINUTES = 60   # a "Now:" reminder fires only within this window after its time
MAX_OFFSET_DAYS = 366
ALERTS_KEY = "last_alerts_run"
ALERT_EVERY = timedelta(minutes=30)
KEEP_NOTIFICATIONS = timedelta(days=7)   # older ones clear themselves so the bell never piles up


def iso_week_key(d: date) -> str:
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def _nice(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.strftime('%a')}, {d.strftime('%b')} {d.day}"


def _week_tuple(key: str) -> tuple[int, int]:
    y, w = key.split("-W")
    return int(y), int(w)


class Scheduler:
    def __init__(self, service, notifier: Notifier | None = None):
        self.service = service
        self.conn = service.conn
        self.notifier: Notifier = notifier or InAppNotifier(service.conn, service._ts)

    def tick(self, now: datetime | None = None) -> list[dict]:
        now = now or self.service.now()
        today = now.date()
        events: list[dict] = []
        with transaction(self.conn):
            events += self._daily(today)
            events += self._weekly(today)
            events += self._reminders(now)
            events += self._alerts(now)
        return events

    # -------------------------------------------------------------- tracker alerts
    def _alerts(self, now: datetime) -> list[dict]:
        """From the weekly list: "Start today", "Due tomorrow / today" and "Past due", once per occurrence.
        Each kind can be switched off in Settings. Notifications older than a week are cleared."""
        last = getattr(self, "_alerts_at", None)
        if last is not None and (now < last or now - last < ALERT_EVERY):
            return []  # every 30 minutes; a clock that went backwards waits
        self._alerts_at = now
        self.conn.execute("DELETE FROM notifications WHERE created_at < ?",
                          ((now - KEEP_NOTIFICATIONS).isoformat(timespec="seconds"),))
        get = self.service._get
        on = {"start": get("notify_start", True), "due": get("notify_due", True), "late": get("notify_late", True)}
        if not get("notify_inapp", True) or not any(on.values()):
            return []
        today = now.date()
        events: list[dict] = []
        own = {r[0] for r in self.conn.execute(  # items with their own reminders keep exactly those
            "SELECT id FROM items WHERE reminders != '[]' OR (remind = 1 AND time IS NOT NULL)")}
        for r in self.service.tracker_week(today.isoformat())["rows"]:
            if r["status"] == "done":
                continue
            key, t, when = r["occ"] or r["due"], r["title"], _nice(r["due"])
            if r["section"] == "past_due":
                if on["late"] and not self._sent(r["id"], key, "pastdue"):
                    self._mark(r["id"], key, "pastdue")
                    events += self._send(f"Past due: {t} (was due {when})", "ti-alert-triangle", r["id"], "pastdue")
                continue
            if on["start"] and r["start_work"] == today.isoformat() and r["start_work"] != r["due"] \
                    and not self._sent(r["id"], key, "start"):
                self._mark(r["id"], key, "start")
                events += self._send(f"Start today: {t} (due {when})", "ti-player-play", r["id"], "start")
            if on["due"] and r["days_until"] in (0, 1) and r["id"] not in own:
                kind = f"offset:{r['days_until']}"   # shared with advance reminders: never twice
                if not self._sent(r["id"], key, kind):
                    self._mark(r["id"], key, kind)
                    events += self._send(f"{'Due today' if r['days_until'] == 0 else 'Due tomorrow'}: {t}",
                                         "ti-bell", r["id"], "advance")
        if len(events) > 3:  # opening the app after a while: one note on screen, the rest wait in the bell
            return [{"type": "toast", "icon": "ti-bell", "text": f"{len(events)} new alerts: past due, due soon and starting work. See the bell."}]
        return events

    # -------------------------------------------------------------- daily
    def _daily(self, today: date) -> list[dict]:
        last = self.service._get(DAILY_KEY)
        if last is not None and date.fromisoformat(last) >= today:
            # Already ran today (or the clock went backwards): nothing to do.
            return []
        rows = self.conn.execute(
            "SELECT * FROM items WHERE rule IS NULL AND done_at IS NULL AND deleted_at IS NULL "
            "AND in_inbox = 0 AND date IS NOT NULL AND date < ? AND kind != 'firm'",  # firm deadlines stay put
            (today.isoformat(),),
        ).fetchall()
        ts = self.service._ts()
        for r in rows:
            self.conn.execute(
                "UPDATE items SET orig_date = COALESCE(orig_date, date), date = ?, rolled = rolled + 1, "
                "updated_at = ? WHERE id = ?",
                (today.isoformat(), ts, r["id"]),
            )
            self.service._log("move", r, today.isoformat())
        self.service._set(DAILY_KEY, today.isoformat())
        events: list[dict] = []
        n = len(rows)
        if n:
            events.append({
                "type": "toast",
                "icon": "ti-arrow-forward-up",
                "text": f"{n} unfinished task{'s' if n != 1 else ''} moved to today",
            })
        events.append({"type": "changed"})
        return events

    # -------------------------------------------------------------- weekly
    def _weekly(self, today: date) -> list[dict]:
        key = iso_week_key(today)
        last = self.service._get(WEEKLY_KEY)
        if last is None:
            # First ever run: remember the week, but there is no "last week" to report.
            self.service._set(WEEKLY_KEY, key)
            return []
        if _week_tuple(last) >= _week_tuple(key):
            return []
        monday = today - timedelta(days=today.weekday())
        prev_start, prev_end = monday - timedelta(days=7), monday - timedelta(days=1)
        counts = learn.daily_counts(self.conn)
        finished = sum(n for d, n in counts.items() if prev_start <= d <= prev_end)
        self.service._set(SUMMARY_KEY, {
            "week": iso_week_key(prev_start),
            "start": prev_start.isoformat(),
            "end": prev_end.isoformat(),
            "completed": finished,
            "recorded_at": self.service._ts(),
        })
        self.service._set(WEEKLY_KEY, key)
        if finished == 0:
            text = "New week, fresh start."
        else:
            text = f"New week. Last week you finished {finished} task{'s' if finished != 1 else ''}."
        return [{"type": "toast", "icon": "ti-calendar-event", "text": text}]

    # -------------------------------------------------------------- reminders
    def _sent(self, item_id: str, occ: str, kind: str) -> bool:
        return self.conn.execute(
            "SELECT 1 FROM sent_reminders WHERE item_id = ? AND occ_date = ? AND kind = ?",
            (item_id, occ, kind)).fetchone() is not None

    def _mark(self, item_id: str, occ: str, kind: str) -> None:
        self.conn.execute(
            "INSERT OR IGNORE INTO sent_reminders(item_id, occ_date, kind, sent_at) VALUES(?,?,?,?)",
            (item_id, occ, kind, self.service._ts()))

    def _send(self, text: str, icon: str, item_id: str, kind: str) -> list[dict]:
        ev = self.notifier.send({"text": text, "icon": icon, "item_id": item_id, "kind": kind})
        return [ev] if ev else []

    def _reminders(self, now: datetime) -> list[dict]:
        """Advance ("Due in 5 days: X") and timed ("Now: X") reminders.

        Each (item, occurrence, offset) fires at most once. Only the single most
        urgent unsent offset fires per occurrence, so opening the app late never
        floods. Done occurrences never fire."""
        today = now.date()
        rows = self.conn.execute(
            "SELECT id, reminders, remind, time FROM items WHERE deleted_at IS NULL AND in_inbox = 0 "
            "AND (reminders != '[]' OR (remind = 1))").fetchall()
        if not rows:
            return []
        offset_ids = [r["id"] for r in rows if json.loads(r["reminders"] or "[]")]
        timed_ids = [r["id"] for r in rows if r["remind"]]
        events: list[dict] = []
        if offset_ids:
            horizon = min(MAX_OFFSET_DAYS, max(max(json.loads(r["reminders"])) for r in rows
                                               if json.loads(r["reminders"] or "[]")))
            # A one-off the rollover carried forward is overdue, not "due today": no advance reminders.
            rolled = {r[0] for r in self.conn.execute(
                "SELECT id FROM items WHERE rule IS NULL AND orig_date IS NOT NULL")}
            offset_ids = [i for i in offset_ids if i not in rolled]
            rng = self.service._range(today, today + timedelta(days=horizon), ids=offset_ids)
            for day in sorted(rng):
                due = date.fromisoformat(day)
                for o in rng[day]:
                    if o["done"] or not o["reminders"]:
                        continue
                    key = o["occ"] or o["date"]
                    eligible = [x for x in o["reminders"] if today >= due - timedelta(days=x)]
                    if not eligible:
                        continue
                    urgent = min(eligible)
                    if self._sent(o["id"], key, f"offset:{urgent}"):
                        continue
                    for x in eligible:  # older offsets are now moot: never fire them later
                        self._mark(o["id"], key, f"offset:{x}")
                    days = (due - today).days
                    when = "Due today" if days == 0 else "Due tomorrow" if days == 1 else f"Due in {days} days"
                    events += self._send(f"{when}: {o['title']}", "ti-bell", o["id"], "advance")
        if timed_ids:
            for o in self.service._range(today, today, ids=timed_ids).get(today.isoformat(), []):
                if o["done"] or not o["remind"] or not o["time"]:
                    continue
                hh, mm = (int(x) for x in o["time"].split(":"))
                at = datetime.combine(today, datetime.min.time()).replace(hour=hh, minute=mm)
                key = o["occ"] or o["date"]
                if now < at or self._sent(o["id"], key, "time"):
                    continue
                self._mark(o["id"], key, "time")
                if now <= at + timedelta(minutes=TIMED_GRACE_MINUTES):
                    events += self._send(f"Now: {o['title']}", "ti-bell", o["id"], "time")
        return events
