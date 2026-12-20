"""The weekly list (Sunday-Saturday): work windows, past-due carry-over, the done record, daily dots, extensions."""
MONTHLY_28 = {"freq": "monthly", "interval": 1, "bymonthday": [28]}
# the test clock's today is Wed 2026-12-16; this week is Sun 12/13 - Sat 12/19


def titles(w, section=None):
    return [r["title"] for r in w["rows"] if section is None or r["section"] == section]


def test_week_runs_sunday_to_saturday_and_shows_work_windows(svc):
    svc.task_create(title="Report", date="2026-12-28", rule=MONTHLY_28, lead_days=14)   # starts 12/14
    svc.task_create(title="Later", date="2027-01-20", lead_days=7)                     # starts 1/13
    svc.task_create(title="Fri thing", date="2026-12-18")
    w = svc.tracker_week()
    assert (w["start"], w["end"], w["current"]) == ("2026-12-13", "2026-12-19", True)
    assert titles(w, "quick") == ["Fri thing"] and titles(w, "working") == ["Report"]
    assert "Later" not in titles(w)


def test_finishing_a_repeat_keeps_it_in_its_week_as_done(svc):
    t = svc.task_create(title="Weekly sync", date="2026-12-16", rule={"freq": "weekly", "byweekday": [2]})
    svc.task_complete(id=t["id"], occ="2026-12-16", done=True)
    w = svc.tracker_week()
    row = next(r for r in w["rows"] if r["title"] == "Weekly sync")
    assert row["status"] == "done" and row["due"] == "2026-12-16" and row["section"] == "done"
    nxt = svc.tracker_week(start="2026-12-20")
    assert next(r for r in nxt["rows"] if r["title"] == "Weekly sync")["due"] == "2026-12-23"


def test_past_due_carries_into_later_weeks_at_the_top_until_done(svc):
    svc.task_create(title="Late filing", date="2026-12-01", kind="firm")
    svc.task_create(title="Normal", date="2026-12-18")
    w = svc.tracker_week()
    assert w["rows"][0]["title"] == "Late filing" and w["rows"][0]["section"] == "past_due"
    assert w["rows"][0]["late_by"] == 15
    assert "Late filing" not in titles(svc.tracker_week(start="2026-12-27"))  # future weeks stay clean


def test_daily_repeats_are_one_row_with_dots(svc):
    t = svc.task_create(title="Inbox zero", date="2026-12-01", rule={"freq": "daily"})
    svc.task_complete(id=t["id"], occ="2026-12-14", done=True)
    d = svc.tracker_week()["daily"][0]
    assert [x["state"] for x in d["dots"]] == ["missed", "done", "missed", "today", "todo", "todo", "todo"]
    assert (d["done_n"], d["total"]) == (1, 7)
    assert "Inbox zero" not in titles(svc.tracker_week())


def test_one_time_extension_vs_permanent_change(svc):
    t = svc.task_create(title="PMIR", date="2026-12-28", rule=MONTHLY_28)
    svc.task_reschedule(id=t["id"], occ="2026-12-28", to="2026-12-18", scope="one")
    row = next(r for r in svc.tracker_week()["rows"] if r["title"] == "PMIR")
    assert row["due"] == "2026-12-18" and row["extended_from"] == "2026-12-28"
    assert svc.task_get(id=t["id"], occ="2027-01-28")["date"] == "2027-01-28"  # the repeat is unchanged
    t2 = svc.task_create(title="Close", date="2026-12-28", rule=MONTHLY_28)
    svc.task_complete(id=t2["id"], occ="2026-12-28", done=True)
    svc.task_reschedule(id=t2["id"], occ="2027-01-28", to="2027-01-25", scope="future")
    assert svc.task_get(id=t2["id"])["rule"]["bymonthday"] == [25]
    assert [r["due"] for r in svc.tracker_week(start="2027-02-21")["rows"] if r["title"] == "Close"] == ["2027-02-25"]


def _tick(svc, clock):
    from todoit.core.scheduler import Scheduler
    return Scheduler(svc).tick()


def test_alerts_for_start_due_and_past_due_once_each(svc, clock):
    svc.task_create(title="Late filing", date="2026-12-01", kind="firm")
    svc.task_create(title="Due tmrw", date="2026-12-17")
    svc.task_create(title="Big report", date="2026-12-30", lead_days=14)   # starts today 12/16
    _tick(svc, clock)
    texts = [n["text"] for n in svc.notifications_list()]
    assert any(t.startswith("Past due: Late filing") for t in texts)
    assert "Due tomorrow: Due tmrw" in texts
    assert any(t.startswith("Start today: Big report") for t in texts)
    from todoit.core.scheduler import Scheduler
    Scheduler(svc).tick()
    assert len(svc.notifications_list()) == len(texts)  # never repeated


def test_alerts_can_be_switched_off_and_old_ones_clear(svc, clock):
    svc.settings_set(key="notify_late", value=False)
    svc.task_create(title="Late filing", date="2026-12-01", kind="firm")
    svc.conn.execute("INSERT INTO notifications(text, icon, created_at, read) VALUES('old', 'ti-bell', '2026-12-01T09:00:00', 0)")
    _tick(svc, clock)
    texts = [n["text"] for n in svc.notifications_list()]
    assert "old" not in texts and not any("Late filing" in t for t in texts)


# ---------------------------------------------------------------- more ways to repeat; everything connected
def test_nth_weekday_of_the_month():
    from todoit.core import recurrence as rc
    r = {"freq": "monthly", "byweekday": [1], "bysetpos": 2}
    assert [d.isoformat() for d in rc.occurrences(r, "2026-12-01", "2026-12-01", "2027-02-28")] == \
        ["2026-12-08", "2027-01-12", "2027-02-09"]
    last = {"freq": "monthly", "byweekday": [4], "bysetpos": -1, "interval": 3}
    assert [d.isoformat() for d in rc.occurrences(last, "2026-12-01", "2026-12-01", "2027-06-30")] == \
        ["2026-12-25", "2027-03-26", "2027-06-25"]
    assert rc.describe(r) == "Monthly on the 2nd Tuesday"
    assert rc.describe(last) == "Quarterly on the last Friday"


def test_several_days_a_week_and_a_span(svc):
    from todoit.core import recurrence as rc
    assert rc.describe({"freq": "weekly", "byweekday": [1, 3]}) == "Every Tue, Thu"
    t = svc.task_create(title="Payroll run", date="2026-12-17", lead_days=2,
                        rule={"freq": "weekly", "byweekday": [3], "span_from": 1})
    assert svc.task_get(id=t["id"])["rule_text"] == "Every week, Tue–Thu"
    w = svc.week(start="2026-12-13")
    on = {d["date"]: [s["title"] for s in d["spans"]] for d in w["days"]}
    assert on["2026-12-15"] == ["Payroll run"] and on["2026-12-16"] == ["Payroll run"] and on["2026-12-17"] == []
    assert [s["title"] for s in svc.today()["spans"]] == ["Payroll run"]  # Wed 12/16 is inside the span


def test_typed_on_today_shows_today_on_week_board_and_tracker(svc):
    r = svc.capture(text="call the bank")
    assert r["tasks"][0]["date"] == "2026-12-16"
    assert "Call the bank" in [o["title"] for o in svc.today()["items"]]
    day = next(d for d in svc.week()["days"] if d["is_today"])
    assert "Call the bank" in [o["title"] for o in day["items"]]
    row = next(x for x in svc.tracker_week()["rows"] if x["title"] == "Call the bank")
    assert row["section"] == "quick"


def test_added_on_a_week_day_shows_on_today_and_tracker(svc):
    svc.task_create(title="Order toner", date="2026-12-16")
    assert "Order toner" in [o["title"] for o in svc.today()["items"]]
    assert "Order toner" in [x["title"] for x in svc.tracker_week()["rows"]]


def test_quick_tasks_group_sits_after_tracked_work_and_past_due_stays_red(svc):
    svc.task_create(title="Old errand", date="2026-12-10")
    svc.task_create(title="Errand", date="2026-12-17")
    svc.task_create(title="Filing", date="2026-12-18", kind="firm")
    w = svc.tracker_week()
    assert [(x["title"], x["section"]) for x in w["rows"] if x["title"] in ("Old errand", "Errand", "Filing")] == \
        [("Old errand", "past_due"), ("Filing", "due"), ("Errand", "quick")]


def test_typed_repeats_fill_the_form():
    from datetime import datetime
    from todoit.core import nlp
    now = datetime(2026, 12, 19, 9, 0)
    p = lambda t: nlp.parse(t, now)
    assert p("Payroll every mon-wed")["rule"]["byweekday"] == [0, 1, 2]
    assert p("Payroll every tue through thu")["rule"]["byweekday"] == [1, 2, 3]
    r = p("Board meeting every 2nd tuesday")
    assert (r["title"], r["rule"]["bysetpos"], r["rule"]["byweekday"], r["date"]) == ("Board meeting", 2, [1], "2027-01-12")
    r = p("Sales tax the 20th quarterly")["rule"]
    assert (r["interval"], r["bymonthday"]) == (3, [20])
    assert p("Report monthly on the last day")["rule"]["bymonthday"] == [-1]
    assert p("Estimated tax first monday of each quarter")["rule"]["interval"] == 3
    assert p("call mom tomorrow 6pm")["rule"] is None



def test_forgotten_start_work_defaults_to_about_one_cycle_ahead(svc):
    from todoit.core.recurrence import default_lead
    assert default_lead({"freq": "weekly", "byweekday": [4]}) == 7
    assert default_lead({"freq": "weekly", "interval": 2, "byweekday": [4]}) == 14
    assert default_lead({"freq": "monthly", "bymonthday": [20]}) == 30
    assert default_lead({"freq": "monthly", "interval": 3, "bymonthday": [20]}) == 30
    assert default_lead({"freq": "yearly"}) == 30
    assert default_lead({"freq": "weekly", "byweekday": [1, 3]}) == 2       # Tue & Thu: never overlap
    assert default_lead({"freq": "weekly", "byweekday": [0, 1, 2, 3, 4]}) == 0
    assert default_lead({"freq": "daily"}) == 0
    t = svc.task_create(title="Timesheets", date="2026-12-25", rule={"freq": "weekly", "byweekday": [4]})
    o = svc.task_get(id=t["id"])
    assert (o["start_work"], o["lead_auto"]) == ("2026-12-18", True)
    svc.task_update(id=t["id"], fields={"lead_days": 0})               # "When due" chosen on purpose stays
    assert svc.task_get(id=t["id"])["start_work"] == "2026-12-25"


def test_a_weekly_repeat_shows_once_per_week(svc):
    t = svc.task_create(title="Timesheets", date="2026-12-18", rule={"freq": "weekly", "byweekday": [4]})
    w = svc.tracker_week()
    assert [(r["due"], r["section"]) for r in w["rows"] if r["title"] == "Timesheets"] == [("2026-12-18", "due")]
    svc.task_complete(id=t["id"], occ="2026-12-18", done=True)
    w = svc.tracker_week()
    assert [(r["due"], r["section"]) for r in w["rows"] if r["title"] == "Timesheets"] == [("2026-12-18", "done")]
