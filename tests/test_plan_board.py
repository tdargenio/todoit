"""Work planning: a work day separate from the due date, the Up next tray, rollover, firm vs flexible."""
from datetime import datetime

from todoit.core import db

# The fake clock starts Wed 2026-12-16; its week is Mon 12-14 .. Sun 12-20.


def ids(cards):
    return [c["id"] for c in cards]


def big_job(svc, **kw):
    return svc.task_create(title="Year-end report", date="2027-01-01", lead_days=21, area="work", **kw)


def test_open_window_waits_in_up_next_and_is_firm(svc):
    t = big_job(svc)
    assert t["kind"] == "firm"
    w = svc.week()
    card = next(c for c in w["ready"] if c["id"] == t["id"])
    assert card["due"] == "2027-01-01" and card["start_work"] == "2026-12-11" and card["days_left"] == 16
    assert all(t["id"] not in ids(d["items"]) for d in w["days"])  # its due date isn't this week


def test_no_window_or_not_started_yet_stays_out_of_the_tray(svc):
    plain = svc.task_create(title="Dentist", date="2026-12-30")
    later = svc.task_create(title="Taxes", date="2027-04-15", lead_days=14)
    someday = svc.task_create(title="Clean garage", date=None)
    r = ids(svc.week()["ready"])
    assert plain["id"] not in r and later["id"] not in r and someday["id"] in r


def test_plan_a_day_then_roll_over_when_missed(svc, clock):
    t = big_job(svc)
    svc.plan_set(id=t["id"], day="2026-12-17")
    w = svc.week()
    assert t["id"] not in ids(w["ready"])
    assert ids(next(d for d in w["days"] if d["date"] == "2026-12-17")["work"]) == [t["id"]]
    assert ids(svc.today(date="2026-12-17")["work"]) == [t["id"]]

    clock.set(datetime(2026, 12, 18, 9))  # Thursday came and went
    w = svc.week()
    card = next(c for c in w["ready"] if c["id"] == t["id"])
    assert card["rolled_from"] == "2026-12-17"
    assert ids(svc.today()["rolled"]) == [t["id"]]
    assert all(t["id"] not in ids(d["work"]) for d in w["days"])

    svc.plan_set(id=t["id"], day="2026-12-22")  # push it to next week
    nxt = svc.week(start="2026-12-21")
    c = next(d for d in nxt["days"] if d["date"] == "2026-12-22")["work"][0]
    assert c["id"] == t["id"] and c["rolled"] == 1
    assert t["id"] not in ids(svc.week()["ready"])


def test_worked_session_does_not_roll(svc, clock):
    t = big_job(svc)
    svc.plan_set(id=t["id"], day="2026-12-16")
    svc.plan_worked(id=t["id"])
    clock.set(datetime(2026, 12, 21, 9))  # next Monday: back in the tray, not "rolled over"
    card = next(c for c in svc.week()["ready"] if c["id"] == t["id"])
    assert card["rolled_from"] is None


def test_back_to_tray_and_finishing_removes_it(svc):
    t = big_job(svc)
    svc.plan_set(id=t["id"], day="2026-12-18")
    svc.plan_set(id=t["id"], day=None)
    assert t["id"] in ids(svc.week()["ready"])
    svc.task_complete(id=t["id"])
    assert t["id"] not in ids(svc.week()["ready"])


def test_firm_deadlines_stay_put_flexible_ones_roll(svc, sched, clock):
    firm = svc.task_create(title="File return", date="2026-12-17", kind="firm")
    flex = svc.task_create(title="Tidy desk", date="2026-12-17")
    assert flex["kind"] == "flexible"
    clock.set(datetime(2026, 12, 19, 9))
    sched.tick(clock())
    assert svc.task_get(id=firm["id"])["date"] == "2026-12-17"
    assert svc.task_get(id=flex["id"])["date"] == "2026-12-19"
    assert ids(svc.today()["past_due"]) == [firm["id"]]


def test_old_type_names_still_work(svc):
    t = svc.task_create(title="X", date="2026-12-20", kind="filing")
    assert t["kind"] == "firm"
    assert svc.task_update(id=t["id"], fields={"kind": "task"})["kind"] == "flexible"
    assert {r["id"] for r in svc.tracker_list(filter="filings")} == set()
    assert {r["id"] for r in svc.tracker_list(filter="flexible")} >= {t["id"]}


def test_step_firm_flag_round_trips(svc):
    t = svc.task_create(title="Audit", date="2027-01-01", lead_days=21,
                        steps=[{"text": "Collect", "lead": 14, "firm": True}, {"text": "Review"}])
    s = svc.task_get(id=t["id"])["steps"]
    assert [x["firm"] for x in s] == [True, False]


def test_repeats_are_planned_per_repeat(svc):
    t = svc.task_create(title="Monthly close", date="2026-12-22", lead_days=7,
                        rule={"freq": "monthly", "bymonthday": [22]})
    card = next(c for c in svc.week()["ready"] if c["id"] == t["id"])
    assert card["occ"] == "2026-12-22"
    svc.plan_set(id=t["id"], occ="2026-12-22", day="2026-12-18")
    assert t["id"] not in ids(svc.week()["ready"])
    jan = svc.week(start="2027-01-18")  # next repeat's window opens Jan 15
    card = next(c for c in jan["ready"] if c["id"] == t["id"])
    assert card["occ"] == "2027-01-22" and card["work_date"] is None


def test_plan_my_week_spreads_work_before_due_dates(svc):
    a = big_job(svc)
    b = svc.task_create(title="Soon", date="2026-12-17", lead_days=5)
    c = svc.task_create(title="Someday thing", date=None)
    n = svc.plan_auto()["planned"]
    assert n == 3 and svc.week()["ready"] == []
    days = {x["id"]: d["date"] for d in svc.week()["days"] for x in d["work"]}
    assert days[b["id"]] <= "2026-12-17"
    assert all("2026-12-16" <= v <= "2026-12-18" for v in days.values())  # Wed..Fri only
    assert len(set(days.values())) >= 2  # spread out, not piled on one day (Thu already has a due item)
    assert a["id"] in days and c["id"] in days


def test_migration_maps_old_types(tmp_path):
    p = tmp_path / "old.db"
    conn = db.open_db(p)
    conn.execute("PRAGMA user_version = 4")
    conn.execute("DROP TABLE work_plan")
    for col in ("msg_id", "conv_id", "thread", "thread_seen", "synced_at"):  # undo v6 too
        conn.execute(f"ALTER TABLE attachments DROP COLUMN {col}")
    for i, (kind, lead) in enumerate([("filing", None), ("task", 7), ("task", None)]):
        conn.execute("INSERT INTO items(id, title, created_at, updated_at, kind, lead_days) VALUES(?,?,?,?,?,?)",
                     (f"i{i}", "t", "x", "x", kind, lead))
    conn.commit()
    conn.close()
    conn = db.open_db(p)
    assert [r[0] for r in conn.execute("SELECT kind FROM items ORDER BY id")] == ["firm", "firm", "flexible"]
    conn.execute("SELECT * FROM work_plan").fetchall()
