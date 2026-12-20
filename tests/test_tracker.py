"""Master tracker (v2): statuses, comments, tracker list/history, reminders,
notifications, daily recap, Excel export, areas, and the account/notify seams."""
import sqlite3
from datetime import date, datetime, timedelta

import pytest

from todoit.core import db
from todoit.core.account import Account, LocalAccount
from todoit.core.nlp import parse
from todoit.core.notify import InAppNotifier, MultiNotifier, Notifier
from todoit.core.scheduler import Scheduler

MONTHLY_1 = {"freq": "monthly", "interval": 1, "bymonthday": [1]}
WEEKLY_WED = {"freq": "weekly", "interval": 1, "byweekday": [2]}
ROW_KEYS = {"id", "title", "category", "area", "frequency", "recurring", "next_due", "occ", "start_work",
            "status", "people", "priority", "last_done", "on_time_pct", "comments", "steps", "steps_done",
            "days_until", "tags", "links",
            "kind", "notes", "weekend", "next_step", "docs", "docs_needed", "mail_new"}


def row_of(svc, id, **kw):
    return next(r for r in svc.tracker_list(**kw) if r["id"] == id)


# ---------------------------------------------------------------- migration

def test_migration_from_v1(tmp_path):
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.executescript("BEGIN;" + db.SCHEMA_V1 + "PRAGMA user_version = 1; COMMIT;")
    conn.execute("INSERT INTO items(id,title,date,done_at,created_at,updated_at) "
                 "VALUES('a','Done one','2026-12-01','2026-12-01T10:00:00','x','x')")
    conn.execute("INSERT INTO items(id,title,date,created_at,updated_at) VALUES('b','Open','2026-12-02','x','x')")
    conn.commit()
    conn.close()
    conn = db.open_db(path)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 7 == db.SCHEMA_VERSION
    st = dict(conn.execute("SELECT id, status FROM items"))
    assert st == {"a": "done", "b": "not_started"}
    r = conn.execute("SELECT people, links, tags, reminders, area, lead_days FROM items WHERE id='b'").fetchone()
    assert tuple(r) == ("[]", "[]", "[]", "[]", "personal", None)
    for t in ("occ_status", "comments", "sent_reminders", "notifications"):
        conn.execute(f"SELECT * FROM {t}")


# ---------------------------------------------------------------- new fields

def test_new_fields_roundtrip(svc):
    t = svc.task_create(title="Quarterly filing", date="2026-12-31", lead_days=10,
                        people=[{"role": "Tech POC", "name": "Dana"}, "Lee"],
                        links=["C:\\Work\\Filings\\Q4", {"label": "Portal", "target": "https://x.example"}],
                        tags=["tax", "Tax", " q4 "], reminders=[1, 10, 5, 3, 5], area="work")
    assert t["lead_days"] == 10 and t["start_work"] == "2026-12-21"
    assert t["people"] == [{"role": "Tech POC", "name": "Dana"}, {"role": "", "name": "Lee"}]
    assert t["links"] == [{"label": "Q4", "target": "C:\\Work\\Filings\\Q4"},
                          {"label": "Portal", "target": "https://x.example"}]
    assert t["tags"] == ["tax", "q4"] and t["reminders"] == [10, 5, 3, 1]
    assert t["area"] == "work" and t["status"] == "not_started"
    g = svc.task_get(id=t["id"])
    assert g == t
    u = svc.task_update(id=t["id"], fields={"lead_days": None, "people": [], "tags": ["x"],
                                            "reminders": [2], "status": "in_progress", "area": "personal",
                                            "links": []})
    assert u["lead_days"] is None and u["start_work"] is None and u["people"] == []
    assert u["tags"] == ["x"] and u["reminders"] == [2] and u["status"] == "in_progress"
    assert u["area"] == "personal" and u["links"] == []


def test_field_validation(svc):
    t = svc.task_create(title="x")
    for bad in ({"status": "finished"}, {"reminders": [-1]}, {"lead_days": -2}, {"area": "school"}):
        with pytest.raises(ValueError):
            svc.task_update(id=t["id"], fields=bad)


# ---------------------------------------------------------------- status sync

def test_one_off_status_syncs_with_done(svc):
    t = svc.task_create(title="x")
    o = svc.task_update(id=t["id"], fields={"status": "done"})
    assert o["done"] and o["status"] == "done"
    o = svc.task_complete(id=t["id"], done=False)
    assert not o["done"] and o["status"] == "not_started"
    svc.task_update(id=t["id"], fields={"status": "waiting"})
    o = svc.task_complete(id=t["id"], done=True)
    assert o["status"] == "done"
    o = svc.task_update(id=t["id"], fields={"status": "in_progress"})  # leaving done un-completes
    assert not o["done"] and o["status"] == "in_progress"
    acts = [r[0] for r in svc.conn.execute("SELECT action FROM activity ORDER BY id")]
    assert acts == ["create", "complete", "uncomplete", "complete", "uncomplete"]


def test_create_with_status_done_records_completion(svc):
    t = svc.task_create(title="Already done", status="done")
    assert t["done"] and t["status"] == "done"
    assert svc.insights()["completed"] == 1


def test_recurring_status_per_occurrence(svc):
    t = svc.task_create(title="Budget", date="2026-12-16", rule=WEEKLY_WED)
    o = svc.task_update(id=t["id"], occ="2026-12-23", fields={"status": "in_progress"})
    assert o["occ"] == "2026-12-23" and o["status"] == "in_progress"
    assert svc.task_get(id=t["id"], occ="2026-12-16")["status"] == "not_started"
    o = svc.task_complete(id=t["id"], occ="2026-12-23", done=True)
    assert o["status"] == "done"
    o = svc.task_complete(id=t["id"], occ="2026-12-23", done=False)
    assert o["status"] == "not_started" and not o["done"]
    # Setting status done completes the occurrence.
    r = svc.tracker_set_status(id=t["id"], occ="2026-12-16", status="done")
    assert svc.task_get(id=t["id"], occ="2026-12-16")["done"] is True
    assert r["occ"] == "2026-12-23"  # tracker moves on to the next open occurrence
    # Week view shows per-occurrence status.
    days = {d["date"]: d["items"] for d in svc.week()["days"]}
    assert days["2026-12-16"][0]["status"] == "done"
    with pytest.raises(ValueError):
        svc.tracker_set_status(id=t["id"], status="past_due")


# ---------------------------------------------------------------- tracker list

def test_tracker_one_row_per_series(svc, clock):
    t = svc.task_create(title="Quarterly filing", date="2026-10-01",
                        rule={"freq": "monthly", "interval": 3, "bymonthday": [1]}, lead_days=10,
                        people=[{"role": "PPM POC", "name": "Lee"}])
    svc.task_complete(id=t["id"], occ="2026-10-01", done=True)
    rows = svc.tracker_list()
    assert len([r for r in rows if r["id"] == t["id"]]) == 1
    r = row_of(svc, t["id"])
    assert set(r) == ROW_KEYS
    assert r["frequency"] == "Every 3 months on the 1st" and r["recurring"]
    assert r["next_due"] == "2027-01-01" and r["occ"] == "2027-01-01"
    assert r["start_work"] == "2026-12-22" and r["days_until"] == 16 and r["status"] == "not_started"
    assert r["people"] == [{"role": "PPM POC", "name": "Lee"}]
    assert r["last_done"] == "2026-12-16T09:30:00" and r["on_time_pct"] is None  # < 2 completions


def test_tracker_oldest_overdue_first_and_past_due(svc):
    t = svc.task_create(title="Weekly report", date="2026-12-02", rule=WEEKLY_WED)
    svc.task_complete(id=t["id"], occ="2026-12-02", done=True)
    r = row_of(svc, t["id"])
    assert r["next_due"] == "2026-12-09" and r["status"] == "past_due" and r["days_until"] == -7
    svc.task_complete(id=t["id"], occ="2026-12-09", done=True)
    r = row_of(svc, t["id"])
    assert r["next_due"] == "2026-12-16" and r["status"] == "not_started" and r["days_until"] == 0
    assert r["on_time_pct"] == 0  # both done on the 16th, after their dates
    hist = svc.tracker_history(id=t["id"])
    assert [h["occ"] for h in hist] == ["2026-12-09", "2026-12-02"]
    assert hist[0] == {"occ": "2026-12-09", "done_at": "2026-12-16T09:30:00", "on_time": False, "days_late": 7}


def test_tracker_filters_and_sorts(svc):
    a = svc.task_create(title="Alpha overdue", date="2026-12-10")
    b = svc.task_create(title="Bravo soon", date="2026-12-20", category="Money")
    c = svc.task_create(title="Charlie later", date="2027-02-01", lead_days=40)
    d = svc.task_create(title="Delta done", date="2026-12-15")
    svc.task_complete(id=d["id"], done=True)
    e = svc.task_create(title="Echo daily", date="2026-12-16", rule={"freq": "daily"})
    f = svc.task_create(title="Foxtrot pending", date=None, tags=["urgent-ish"])
    ids = lambda rows: [r["id"] for r in rows]
    allrows = svc.tracker_list()
    assert ids(allrows)[0] == a["id"]  # past due first
    assert ids(allrows)[-2:] == [f["id"], d["id"]]  # undated after dated, finished last
    assert ids(svc.tracker_list(filter="past_due")) == [a["id"]]
    assert set(ids(svc.tracker_list(filter="due_soon"))) == {b["id"], e["id"]}
    assert ids(svc.tracker_list(filter="recurring")) == [e["id"]]
    assert e["id"] not in ids(svc.tracker_list(filter="one_time"))
    assert ids(svc.tracker_list(filter="done")) == [d["id"]]
    assert ids(svc.tracker_list(category="Money")) == [b["id"]]
    assert ids(svc.tracker_list(q="URGENT")) == [f["id"]]
    assert ids(svc.tracker_list(sort="title"))[:2] == [a["id"], b["id"]]
    st = svc.tracker_list(sort="status")
    assert st[0]["status"] == "past_due" and st[-1]["status"] == "done"
    starts = [r["start_work"] for r in svc.tracker_list(sort="start")]
    assert starts[:2] == ["2026-12-16", "2026-12-23"]  # Echo daily starts on its day; Charlie: Feb 1 - 40 days
    assert svc.dispatch("tracker.list", {"filter": "past_due"})[0]["id"] == a["id"]
    with pytest.raises(ValueError):
        svc.tracker_list(filter="nope")
    with pytest.raises(ValueError):
        svc.tracker_list(sort="nope")


def test_tracker_ended_series_has_no_next_due(svc):
    t = svc.task_create(title="Short run", date="2026-12-14",
                        rule={"freq": "daily", "until": "2026-12-15"})
    for occ in ("2026-12-14", "2026-12-15"):
        svc.task_complete(id=t["id"], occ=occ, done=True)
    r = row_of(svc, t["id"])
    assert r["next_due"] is None and r["occ"] is None and r["status"] == "done" and r["days_until"] is None
    assert t["id"] in [x["id"] for x in svc.tracker_list(filter="done")]


def test_tracker_history_one_off_rolled_is_late(svc, sched, clock):
    sched.tick(clock())
    t = svc.task_create(title="x", date="2026-12-16")
    clock.set(datetime(2026, 12, 18, 9))
    sched.tick(clock())
    svc.task_complete(id=t["id"], done=True)
    h = svc.tracker_history(id=t["id"])
    assert h == [{"occ": "2026-12-16", "done_at": "2026-12-18T09:00:00", "on_time": False, "days_late": 2}]
    # A user move resets the plan: the new date counts.
    t2 = svc.task_create(title="y", date="2026-12-17")
    svc.task_move(id=t2["id"], to="2026-12-18")
    svc.task_complete(id=t2["id"], done=True)
    assert svc.tracker_history(id=t2["id"])[0]["on_time"] is True


def test_tracker_on_time_pct_needs_two(svc, clock):
    t = svc.task_create(title="Daily", date="2026-12-14", rule={"freq": "daily"})
    svc.task_complete(id=t["id"], occ="2026-12-16", done=True)
    assert row_of(svc, t["id"])["on_time_pct"] is None
    clock.set(datetime(2026, 12, 17, 9))
    svc.task_complete(id=t["id"], occ="2026-12-17", done=True)
    svc.task_complete(id=t["id"], occ="2026-12-14", done=True)
    assert row_of(svc, t["id"])["on_time_pct"] == 67


# ---------------------------------------------------------------- comments

def test_comments(svc, clock):
    t = svc.task_create(title="Filing", date="2026-12-16", rule=WEEKLY_WED)
    c1 = svc.comments_add(id=t["id"], text="Waiting on Dana")
    clock.advance(minutes=5)
    c2 = svc.dispatch("comments.add", {"id": t["id"], "text": "Got it", "occ": "2026-12-23"})
    assert set(c1) == {"id", "text", "created_at", "occ", "edited_at"}
    assert c1["occ"] is None and c2["occ"] == "2026-12-23"
    assert [c["text"] for c in svc.comments_list(id=t["id"])] == ["Waiting on Dana", "Got it"]
    assert row_of(svc, t["id"])["comments"] == 2
    assert svc.comments_delete(comment_id=c1["id"]) is True
    assert [c["id"] for c in svc.comments_list(id=t["id"])] == [c2["id"]]
    with pytest.raises(ValueError):
        svc.comments_add(id=t["id"], text="  ")
    with pytest.raises(ValueError):
        svc.comments_add(id=t["id"], text="x", occ="2026-12-24")


# ---------------------------------------------------------------- reminders

def _bell(events):
    return [e["text"] for e in events if e.get("icon") == "ti-bell"]


def test_offset_reminders_fire_once_each_in_order(svc, sched, clock):
    clock.set(datetime(2026, 12, 1, 8))
    sched.tick(clock())
    t = svc.task_create(title="Quarterly filing", date="2026-12-20", reminders=[10, 5, 3, 1])
    fired = []
    for day in range(1, 22):
        clock.set(datetime(2026, 12, day, 8))
        for _ in range(3):  # several ticks per day
            fired.append((day, _bell(sched.tick(clock()))))
    flat = [(d, txt) for d, ts in fired for txt in ts]
    assert flat == [(10, "Due in 10 days: Quarterly filing"), (15, "Due in 5 days: Quarterly filing"),
                    (17, "Due in 3 days: Quarterly filing"), (19, "Due tomorrow: Quarterly filing")]
    assert len(svc.notifications_list()) == 3  # the Dec 10 one cleared itself after a week


def test_offset_reminders_no_flood_when_opened_late(svc, sched, clock):
    sched.tick(clock())
    svc.task_create(title="Filing", date="2026-12-18", reminders=[10, 5, 3, 1])
    # Created 2 days before due with all offsets already passed except 1: only one fires.
    assert _bell(sched.tick(clock())) == ["Due in 2 days: Filing"]
    clock.set(datetime(2026, 12, 17, 9))
    assert _bell(sched.tick(clock())) == ["Due tomorrow: Filing"]
    clock.set(datetime(2026, 12, 18, 9))
    assert _bell(sched.tick(clock())) == []


def test_offset_reminders_skip_done_and_recurring_per_occurrence(svc, sched, clock):
    sched.tick(clock())
    t = svc.task_create(title="Rent", date="2027-01-01", rule=MONTHLY_1, reminders=[3])
    svc.task_complete(id=t["id"], occ="2027-01-01", done=True)
    clock.set(datetime(2026, 12, 29, 9))
    assert _bell(sched.tick(clock())) == []
    clock.set(datetime(2027, 1, 29, 9))
    assert _bell(sched.tick(clock())) == ["Due in 3 days: Rent"]
    assert _bell(sched.tick(clock())) == []


def test_timed_reminder(svc, sched, clock):
    sched.tick(clock())
    t = svc.task_create(title="Call Sam", date="2026-12-16", time="10:00", remind=True)
    assert _bell(sched.tick(clock())) == []  # 09:30
    clock.set(datetime(2026, 12, 16, 10, 0, 20))
    ev = [e for e in sched.tick(clock()) if e.get("icon") == "ti-bell"]
    assert ev == [{"type": "toast", "icon": "ti-bell", "text": "Now: Call Sam", "item_id": t["id"]}]
    clock.advance(minutes=1)
    assert _bell(sched.tick(clock())) == []
    # Missed by hours: no misleading "Now:" toast.
    svc.task_create(title="Stretch", date="2026-12-16", time="06:00", remind=True)
    assert _bell(sched.tick(clock())) == []
    # Done items never fire.
    d = svc.task_create(title="Done thing", date="2026-12-16", time="10:30", remind=True)
    svc.task_complete(id=d["id"], done=True)
    clock.set(datetime(2026, 12, 16, 10, 31))
    assert _bell(sched.tick(clock())) == []


def test_timed_reminder_recurring_daily(svc, sched, clock):
    sched.tick(clock())
    svc.task_create(title="Meds", date="2026-12-16", time="09:00", remind=True, rule={"freq": "daily"})
    out = []
    for day in (16, 17, 18):
        for minute in (0, 1, 2):
            clock.set(datetime(2026, 12, day, 9, minute))
            out += _bell(sched.tick(clock()))
    assert out == ["Now: Meds"] * 3


def test_notifications_list_and_read_all(svc, sched, clock):
    sched.tick(clock())
    svc.task_create(title="A", date="2026-12-17", reminders=[1])
    svc.task_create(title="B", date="2026-12-16", reminders=[0])
    sched.tick(clock())
    n = svc.notifications_list()
    assert len(n) == 2
    assert set(n[0]) == {"id", "text", "icon", "created_at", "read", "item_id"}
    assert n[0]["id"] > n[1]["id"] and not n[0]["read"]
    assert {x["text"] for x in n} == {"Due tomorrow: A", "Due today: B"}
    assert svc.dispatch("notifications.read_all", {}) == 2
    assert all(x["read"] for x in svc.notifications_list())
    assert svc.notifications_read_all() == 0


def test_notifier_is_pluggable(svc, clock):
    sent = []

    class Email:
        def send(self, n):
            sent.append(n)
            return None

    class Broken:
        def send(self, n):
            raise RuntimeError("smtp down")

    notifier = MultiNotifier(InAppNotifier(svc.conn, svc._ts), Email(), Broken())
    assert isinstance(notifier, Notifier)
    s = Scheduler(svc, notifier)
    s.tick(clock())
    svc.task_create(title="X", date="2026-12-17", reminders=[1])
    assert _bell(s.tick(clock())) == ["Due tomorrow: X"]
    assert sent[0]["text"] == "Due tomorrow: X" and sent[0]["kind"] == "advance"


# ---------------------------------------------------------------- recap

def test_recap_daily(svc, sched, clock):
    sched.tick(clock())
    a = svc.task_create(title="Finished", date="2026-12-16")
    svc.task_complete(id=a["id"], done=True)
    svc.task_create(title="Unfinished", date="2026-12-16")
    r = svc.task_create(title="Daily walk", date="2026-12-16", rule={"freq": "daily"})
    svc.task_create(title="Tomorrow thing", date="2026-12-17")
    clock.set(datetime(2026, 12, 17, 8))
    sched.tick(clock())  # rolls "Unfinished" to today
    rec = svc.recap_daily()
    assert set(rec) == {"date", "done", "missed", "done_count", "missed_count", "text"}
    assert rec["date"] == "2026-12-16"
    assert rec["done"] == ["Finished"]
    assert sorted(rec["missed"]) == ["Daily walk", "Unfinished"]
    assert rec["done_count"] == 1 and rec["missed_count"] == 2
    assert rec["text"] == "Yesterday: 1 done, 2 left undone."


def test_recap_empty_and_all_done(svc, clock):
    assert svc.recap_daily()["text"] == "Yesterday was quiet: nothing planned, nothing checked off."
    clock.set(datetime(2026, 12, 15, 9))
    t = svc.task_create(title="x")
    svc.task_complete(id=t["id"], done=True)
    clock.set(datetime(2026, 12, 16, 9))
    assert svc.recap_daily(date="2026-12-15")["text"] == "Yesterday: 1 done and nothing left behind."


# ---------------------------------------------------------------- export

def test_export_excel(svc, tmp_path, clock):
    openpyxl = pytest.importorskip("openpyxl")
    t = svc.task_create(title="Quarterly filing", date="2026-12-02", rule=WEEKLY_WED, lead_days=2,
                        people=[{"role": "Tech POC", "name": "Dana"}])
    svc.task_complete(id=t["id"], occ="2026-12-02", done=True)
    svc.comments_add(id=t["id"], text="note")
    svc.task_create(title="Buy milk", date="2026-12-17")
    out = svc.dispatch("export.excel", {"path": str(tmp_path / "out" / "tracker")})
    assert out.endswith("tracker.xlsx")
    wb = openpyxl.load_workbook(out)
    assert wb.sheetnames == ["Tracker", "Steps", "Completion history", "This week"]
    ws = wb["Tracker"]
    assert [c.value for c in ws[1]] == ["Task", "Category", "Frequency", "Next due", "Start work", "Status",
                                        "People", "Last done", "On-time %", "Comments count", "Deadline", "Priority",
                                        "Steps done", "Next step", "Next step planned", "Sticky note"]
    assert ws["A1"].fill.fgColor.rgb.endswith("00152C") and ws["A1"].font.bold
    assert ws.freeze_panes == "A2"
    first = [c.value for c in ws[2]]
    assert first[0] == "Quarterly filing" and first[5] == "Past due"
    assert first[3] == datetime(2026, 12, 9) and first[4] == datetime(2026, 12, 7)  # real dates
    assert first[6] == "Tech POC: Dana" and first[9] == 1
    assert first[10] == "Firm" and not first[11]
    hs = wb["Completion history"]
    assert [c.value for c in hs[2]][0] == "Quarterly filing"
    assert hs.cell(row=2, column=3).value == datetime(2026, 12, 16, 9, 30)
    assert hs.cell(row=2, column=4).value == "14 days late"
    bs = wb["This week"]
    assert bs.cell(row=1, column=1).value == "SUN 12/13" and bs.cell(row=1, column=8).value == "Pending"
    col_thu = [bs.cell(row=r, column=5).value for r in range(2, bs.max_row + 1)]
    assert "Buy milk" in col_thu


# ---------------------------------------------------------------- areas

def test_parse_area():
    now = datetime(2026, 12, 16, 9)
    assert parse("work: send deck friday", now)["area"] == "work"
    assert parse("work: send deck friday", now)["title"] == "Send deck"
    assert parse("buy printer ink for work", now)["area"] == "work"
    assert parse("prep the client call tomorrow", now)["area"] == "work"
    assert parse("quarterly filing every 3 months", now)["area"] == "work"
    assert parse("team meeting at 2pm", now)["area"] == "work"
    assert parse("call mom", now)["area"] == "personal"
    assert parse("buy milk", now)["area"] == "personal"
    assert parse("walk the dog #work", now)["area"] == "work"
    assert parse("personal: read report card", now)["area"] == "personal"


def test_area_filters_everywhere(svc, tmp_path):
    w = svc.task_create(text="work: send deck")
    p = svc.task_create(text="call mom")
    wr = svc.task_create(title="Standup", rule={"freq": "daily"}, date="2026-12-16", area="work")
    svc.task_create(title="Someday work", date=None, area="work")
    assert w["area"] == "work" and p["area"] == "personal"
    ids = lambda items: {o["id"] for o in items}
    assert ids(svc.today(area="work")["items"]) == {w["id"], wr["id"]}
    assert ids(svc.today(area="personal")["items"]) == {p["id"]}
    assert len(svc.today(area="all")["items"]) == 3 == len(svc.today()["items"])
    wk = svc.week(area="personal")
    assert ids(o for d in wk["days"] for o in d["items"]) == {p["id"]} and wk["pending"] == []
    assert len(svc.week(area="work")["pending"]) == 1
    m = svc.month(year=2026, month=12, area="personal")
    assert ids(o for row in m["weeks"] for c in row for o in c["items"]) == {p["id"]}
    assert ids(svc.day(date="2026-12-16", area="work")["items"]) == {w["id"], wr["id"]}
    assert all(r["area"] == "work" for r in svc.tracker_list(area="work"))
    assert len(svc.tracker_list(area="personal")) == 1
    assert ids(svc.search(q="mom", area="work")["tasks"]) == set()
    assert ids(svc.search(q="mom", area="personal")["tasks"]) == {p["id"]}
    svc.task_complete(id=w["id"], done=True)
    assert svc.insights(area="work")["completed"] == 1
    assert svc.insights(area="personal")["completed"] == 0
    assert svc.recap_daily(date="2026-12-16", area="personal")["done"] == []
    assert svc.recap_daily(date="2026-12-16", area="work")["done"] == ["Send deck"]
    out = svc.export_excel(path=str(tmp_path / "w.xlsx"), area="personal")
    openpyxl = pytest.importorskip("openpyxl")
    assert openpyxl.load_workbook(out)["Tracker"].max_row == 2
    with pytest.raises(ValueError):
        svc.today(area="school")
    assert svc.task_update(id=p["id"], fields={"area": "work"})["area"] == "work"


def test_inbox_keeps_parsed_area(svc):
    e = svc.inbox_add(text="client invoice follow-up")
    svc.inbox_accept(id=e["id"])
    assert svc.task_get(id=e["id"])["area"] == "work"


# ---------------------------------------------------------------- account seam

def test_account_status(svc):
    assert svc.dispatch("account.status", {}) == {"signed_in": False, "provider": "local", "email": None}
    acct = LocalAccount()
    assert isinstance(acct, Account)
    assert acct.sign_in(email="a@b.c") is False and acct.user() is None and acct.signed_in() is False


# --- superseded misses (found with the Store demo data) -------------------------------
def test_old_weekly_miss_is_not_debt_once_a_later_one_is_done(svc):
    # Wed 2026-12-16 today. Weekly on Wednesday since Nov 18: missed Nov 18, did Nov 25, missed Dec 2 and Dec 9.
    t = svc.task_create(title="Gym", date="2026-11-18", rule={"freq": "weekly", "interval": 1, "byweekday": [2]})
    svc.task_complete(t["id"], occ="2026-11-25")
    r = row_of(svc, t["id"])
    assert r["status"] == "past_due"
    assert r["next_due"] == "2026-12-09"  # only the latest miss counts for a weekly task


def test_weekly_all_caught_up_shows_today(svc):
    t = svc.task_create(title="Gym", date="2026-11-18", rule={"freq": "weekly", "interval": 1, "byweekday": [2]})
    svc.task_complete(t["id"], occ="2026-12-09")
    r = row_of(svc, t["id"])
    assert r["next_due"] == "2026-12-16" and r["status"] != "past_due"


def test_missed_filing_stays_past_due_until_done(svc):
    t = svc.task_create(title="Quarterly filing", date="2026-06-15", rule={"freq": "monthly", "interval": 3, "bymonthday": [15]})
    svc.task_complete(t["id"], occ="2026-06-15")
    r = row_of(svc, t["id"])  # Sep 15 missed, Dec 15 missed: the oldest unpaid one is what you owe
    assert r["status"] == "past_due" and r["next_due"] == "2026-09-15"
    svc.task_complete(t["id"], occ="2026-09-15")
    assert row_of(svc, t["id"])["next_due"] == "2026-12-15"


def test_default_sort_puts_finished_last(svc):
    old = svc.task_create(title="Old errand", date="2026-12-01")
    svc.task_complete(old["id"])
    soon = svc.task_create(title="Due Friday", date="2026-12-18")
    late = svc.task_create(title="Overdue thing", date="2026-12-10")
    order = [r["title"] for r in svc.tracker_list() if r["title"] in ("Old errand", "Due Friday", "Overdue thing")]
    assert order == ["Overdue thing", "Due Friday", "Old errand"]
