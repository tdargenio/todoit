"""Regression tests for the bugs that broke v23 (see REBUILD_PLAN.md)."""
from datetime import date, datetime, timedelta

from todoit.core import db
from todoit.core.scheduler import Scheduler


def _snapshot(conn):
    tables = ["items", "completions", "overrides", "settings", "activity"]
    return {t: [tuple(r) for r in conn.execute(f"SELECT * FROM {t} ORDER BY 1, 2")] for t in tables}


# (1) tick is idempotent and never emits duplicate events ----------------------

def test_tick_many_times_same_day_is_idempotent(svc, sched, clock):
    svc.task_create(title="Old thing", date="2026-12-14")
    first = sched.tick(clock())
    assert any(e["type"] == "toast" for e in first)
    snap = _snapshot(svc.conn)
    for i in range(100):
        clock.advance(seconds=60)
        assert sched.tick(clock()) == []
    assert _snapshot(svc.conn) == snap


def test_weekly_toast_emitted_once_per_iso_week(svc, sched, clock):
    sched.tick(clock())  # first run: establishes the week
    # Jump to next Monday, then tick every minute for a day: exactly one weekly toast.
    clock.set(datetime(2026, 12, 21, 0, 0, 30))
    weekly = []
    for _ in range(24 * 60):
        weekly += [e for e in sched.tick(clock()) if e.get("icon") == "ti-calendar-event"]
        clock.advance(minutes=1)
    assert len(weekly) == 1
    # Rest of the week (Tue 00:00 -> Sun): no more weekly toasts.
    for _ in range(5):
        clock.advance(days=1)
        weekly += [e for e in sched.tick(clock()) if e.get("icon") == "ti-calendar-event"]
    assert len(weekly) == 1


def test_first_ever_run_has_no_weekly_toast(svc, sched, clock):
    events = sched.tick(clock())
    assert not [e for e in events if e["type"] == "toast"]
    assert svc.settings_get("last_weekly_run") == "2026-W51"
    assert svc.settings_get("last_daily_run") == "2026-12-16"


def test_weekly_summary_counts_last_week(svc, sched, clock):
    sched.tick(clock())
    for i in range(3):
        t = svc.task_create(title=f"Thing {i}", date="2026-12-16")
        svc.task_complete(id=t["id"], done=True)
    clock.set(datetime(2026, 12, 21, 8, 0))
    events = sched.tick(clock())
    toasts = [e["text"] for e in events if e["type"] == "toast"]
    assert "New week. Last week you finished 3 tasks." in toasts
    summary = svc.settings_get("week_summary")
    assert summary["completed"] == 3 and summary["week"] == "2026-W51"


# (2) weekly recurring never shows two copies --------------------------------

def test_completed_weekly_recurring_never_duplicates(svc, sched, clock):
    t = svc.task_create(title="Review weekly budget", date="2026-12-16",
                        rule={"freq": "weekly", "interval": 1, "byweekday": [2], "bymonthday": [], "until": None})
    svc.task_complete(id=t["id"], occ="2026-12-16", done=True)
    for week in range(6):
        clock.set(datetime(2026, 12, 16, 9) + timedelta(weeks=week))
        sched.tick(clock())
        w = svc.week()
        copies = [o for d in w["days"] for o in d["items"] if o["id"] == t["id"]]
        assert len(copies) == 1, f"week {week}: {copies}"
        assert copies[0]["date"] == (date(2026, 12, 16) + timedelta(weeks=week)).isoformat()
        assert copies[0]["done"] is (week == 0)
        assert not [o for o in w["pending"] if o["id"] == t["id"]]
    # Only ever one row in the items table.
    assert svc.conn.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 1


# (3) the rollover moves YESTERDAY's unfinished one-offs to today -------------

def test_midnight_rollover_moves_yesterday_to_today(svc, sched, clock):
    sched.tick(clock())
    y = svc.task_create(title="Yesterday's unfinished", date="2026-12-16")
    done = svc.task_create(title="Finished", date="2026-12-16")
    svc.task_complete(id=done["id"], done=True)
    future = svc.task_create(title="Tomorrow's", date="2026-12-17")
    clock.set(datetime(2026, 12, 17, 0, 0, 5))  # just after midnight
    events = sched.tick(clock())
    assert {"type": "toast", "icon": "ti-arrow-forward-up", "text": "1 unfinished task moved to today"} in events
    assert svc.task_get(id=y["id"])["date"] == "2026-12-17"
    assert svc.task_get(id=future["id"])["date"] == "2026-12-17"   # not pushed to the 18th
    assert svc.task_get(id=done["id"])["date"] == "2026-12-16"     # finished stays put
    today_ids = [o["id"] for o in svc.today()["items"]]
    assert today_ids.count(y["id"]) == 1 and today_ids.count(future["id"]) == 1
    assert svc.conn.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 3


def test_rollover_does_not_touch_recurring_pending_or_inbox(svc, sched, clock):
    sched.tick(clock())
    rec = svc.task_create(title="Daily", date="2026-12-16",
                          rule={"freq": "daily", "interval": 1})
    pend = svc.task_create(title="Someday", date=None)
    svc.inbox_add(text="idea thing")
    clock.set(datetime(2026, 12, 17, 8))
    events = sched.tick(clock())
    assert not [e for e in events if e["type"] == "toast"]
    assert svc.task_get(id=rec["id"])["recurring"]
    assert svc.conn.execute("SELECT date FROM items WHERE id=?", (rec["id"],)).fetchone()[0] == "2026-12-16"
    assert svc.task_get(id=pend["id"])["date"] is None


# (4) clock jumps over several days: one rollover catches up -----------------

def test_weekend_gap_catches_up_with_one_rollover(svc, sched, clock):
    clock.set(datetime(2026, 12, 18, 17, 0))  # Friday
    sched.tick(clock())
    a = svc.task_create(title="Friday task", date="2026-12-18")
    b = svc.task_create(title="Saturday task", date="2026-12-19")
    c = svc.task_create(title="Monday task", date="2026-12-21")
    clock.set(datetime(2026, 12, 21, 8, 15))  # laptop opened Monday morning
    events = sched.tick(clock())
    toasts = [e for e in events if e["type"] == "toast"]
    assert [e["text"] for e in toasts if e["icon"] == "ti-arrow-forward-up"] == ["2 unfinished tasks moved to today"]
    assert len([e for e in toasts if e["icon"] == "ti-calendar-event"]) == 1
    for t in (a, b, c):
        assert svc.task_get(id=t["id"])["date"] == "2026-12-21"
    # Rolled exactly once each, one move activity each.
    rolled = dict(svc.conn.execute("SELECT id, rolled FROM items"))
    assert rolled[a["id"]] == 1 and rolled[b["id"]] == 1 and rolled[c["id"]] == 0
    assert sched.tick(clock()) == []


def test_clock_going_backwards_does_nothing(svc, sched, clock):
    clock.set(datetime(2026, 12, 20, 9))
    sched.tick(clock())
    t = svc.task_create(title="x", date="2026-12-19")
    clock.set(datetime(2026, 12, 18, 9))
    assert sched.tick(clock()) == []
    assert svc.task_get(id=t["id"])["date"] == "2026-12-19"
    assert svc.settings_get("last_daily_run") == "2026-12-20"


def test_tick_uses_service_clock_by_default(svc, sched, clock):
    events = sched.tick()
    assert svc.settings_get("last_daily_run") == "2026-12-16"
    assert events == [{"type": "changed"}]
