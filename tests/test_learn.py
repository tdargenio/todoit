from datetime import date, datetime, timedelta

from todoit.core import learn


def _complete_at(svc, clock, title, category, when, planned=None, time=None):
    clock.set(when)
    t = svc.task_create(title=title, category=category, date=planned or when.date().isoformat(), time=time)
    svc.task_complete(id=t["id"], done=True)
    return t


def test_categorize_day_one(conn):
    assert learn.categorize("pay the electricity bill", conn) == "Money"
    assert learn.categorize("dentist checkup", conn) == "Health"
    assert learn.categorize("qwerty asdf", conn) == "Focus"
    assert learn.categorize("", None) == "Focus"


def test_categorize_learns_from_user(svc):
    assert learn.categorize("zumba class", svc.conn) == "Focus"
    for i in range(3):
        svc.task_create(title=f"zumba class {i}", category="Health")
    assert learn.categorize("zumba", svc.conn) == "Health"
    # User's own labels can override the seed prior
    for i in range(6):
        svc.task_create(title="walk the dog", category="Home")
    assert learn.categorize("walk the dog", svc.conn) == "Home"


def test_empty_db_no_suggestions_and_empty_insights(conn):
    today = date(2026, 12, 16)
    assert learn.suggestions(conn, today) == []
    i = learn.insights(conn, today)
    assert i["completed"] == 0 and i["on_time_pct"] is None and i["best_day"] is None
    assert i["longest_streak"] == 0 and sum(i["heatmap"]) == 0 and sum(i["hours"]) == 0


def test_insights_real_numbers(svc, clock):
    # Completed Mon 14 (on time), Tue 15 x2 (one late: planned 14th), Wed 16 (on time)
    _complete_at(svc, clock, "a", "Focus", datetime(2026, 12, 14, 9))
    _complete_at(svc, clock, "b", "Focus", datetime(2026, 12, 15, 14))
    _complete_at(svc, clock, "c", "Focus", datetime(2026, 12, 15, 14, 30), planned="2026-12-14")
    _complete_at(svc, clock, "d", "Focus", datetime(2026, 12, 16, 20))
    _complete_at(svc, clock, "e", "Focus", datetime(2026, 12, 10, 20))
    i = learn.insights(svc.conn, date(2026, 12, 16))
    assert i["completed"] == 5
    assert i["heatmap"][-1] == 1 and i["heatmap"][-2] == 2 and i["heatmap"][-3] == 1
    assert i["heatmap"][-7] == 1 and len(i["heatmap"]) == 182
    assert i["hours"][14] == 2 and i["hours"][9] == 1 and i["hours"][20] == 2
    assert i["on_time_pct"] == 80
    assert i["longest_streak"] == 3
    assert i["best_day"] == "Tuesday"


def test_rolled_over_completion_is_late(svc, clock):
    from todoit.core.scheduler import Scheduler
    s = Scheduler(svc)
    s.tick(clock())
    t = svc.task_create(title="x", date="2026-12-16")
    clock.set(datetime(2026, 12, 17, 9))
    s.tick(clock())
    svc.task_complete(id=t["id"], done=True)
    assert learn.insights(svc.conn, date(2026, 12, 17))["on_time_pct"] == 0


def test_recurring_completions_count(svc, clock):
    t = svc.task_create(title="Run", date="2026-12-14", rule={"freq": "daily"})
    svc.task_complete(id=t["id"], occ="2026-12-14", done=True)
    svc.task_complete(id=t["id"], occ="2026-12-15", done=True)
    i = learn.insights(svc.conn, date(2026, 12, 16))
    assert i["completed"] == 2 and i["on_time_pct"] == 0  # both done on the 16th, after the planned days


def test_best_day_needs_evidence(svc, clock):
    for d in range(14, 18):
        _complete_at(svc, clock, "x", "Focus", datetime(2026, 12, d, 9))
    assert learn.insights(svc.conn, date(2026, 12, 17))["best_day"] is None


def test_time_suggestion_threshold(svc, clock):
    # 7 errands completed at ~17:00: below the threshold, no timing suggestion.
    base = datetime(2026, 11, 2, 17, 0)
    for k in range(7):
        _complete_at(svc, clock, f"errand {k}", "Errand", base + timedelta(days=k))
    clock.set(datetime(2026, 12, 16, 8, 0))
    svc.task_create(title="Grocery run", category="Errand", date="2026-12-16", time="09:00")
    assert [s for s in svc.suggestions() if s["id"].startswith("time:")] == []
    # 8th completion -> evidence is enough.
    _complete_at(svc, clock, "errand 8", "Errand", base + timedelta(days=8))
    clock.set(datetime(2026, 12, 16, 8, 0))
    sugg = svc.suggestions()
    assert len(sugg) == 1
    s = sugg[0]
    assert set(s) == {"id", "title", "body", "action", "basis"}
    assert s["basis"] == "Based on 8 completed errands"
    assert s["action"]["method"] == "task.update"
    assert s["action"]["payload"]["fields"] == {"time": "17:00"}
    assert "5 PM" in s["title"]
    # Applying it through dispatch works.
    svc.dispatch(s["action"]["method"], s["action"]["payload"])
    assert svc.suggestions() == []


def test_time_suggestion_needs_two_hour_gap(svc, clock):
    base = datetime(2026, 11, 2, 17, 0)
    for k in range(10):
        _complete_at(svc, clock, f"errand {k}", "Errand", base + timedelta(days=k))
    clock.set(datetime(2026, 12, 16, 8, 0))
    svc.task_create(title="Grocery run", category="Errand", date="2026-12-16", time="15:30")
    assert svc.suggestions() == []


def test_time_suggestion_not_for_passed_hour(svc, clock):
    base = datetime(2026, 11, 2, 9, 0)
    for k in range(10):
        _complete_at(svc, clock, f"errand {k}", "Errand", base + timedelta(days=k))
    clock.set(datetime(2026, 12, 16, 13, 0))
    svc.task_create(title="Grocery run", category="Errand", date="2026-12-16", time="18:00")
    assert svc.suggestions() == []


def test_inbox_suggestion(svc, clock):
    e = svc.inbox_add(text="xyzzy thing")
    sugg = svc.suggestions()
    assert len(sugg) == 1
    s = sugg[0]
    assert s["action"] == {"method": "inbox.accept", "payload": {"id": e["id"]}}
    assert s["basis"] == "Based on how full your next 7 days are"
    assert s["body"] == "Captured today."
    clock.set(datetime(2026, 12, 19, 9))
    assert svc.suggestions()[0]["body"] == "It has been in your inbox for 3 days."


def test_inbox_suggestion_uses_category_weekday_with_evidence(svc, clock):
    # 8 errands, all on Saturdays
    for k in range(8):
        _complete_at(svc, clock, f"errand {k}", "Errand", datetime(2026, 10, 3, 10) + timedelta(weeks=k))
    clock.set(datetime(2026, 12, 16, 9))
    e = svc.inbox_add(text="buy a new lamp")
    assert e["suggestion"]["date"] == "2026-12-19" and e["suggestion"]["label"] == "Saturday"
    s = svc.suggestions()[0]
    assert s["basis"] == "Based on 8 completed errands"


def test_at_most_two_suggestions(svc, clock):
    base = datetime(2026, 11, 2, 17, 0)
    for k in range(10):
        _complete_at(svc, clock, f"errand {k}", "Errand", base + timedelta(days=k))
    clock.set(datetime(2026, 12, 16, 8, 0))
    svc.task_create(title="Grocery run", category="Errand", date="2026-12-16", time="09:00")
    svc.task_create(title="Pick up parcel", category="Errand", date="2026-12-16", time="10:00")
    svc.inbox_add(text="a")
    svc.inbox_add(text="b")
    assert len(svc.suggestions()) == 2


def test_seed_items_are_not_training_data(svc):
    from todoit.core import seed
    seed.seed(svc)
    assert learn.categorize("capture bar", svc.conn) == "Focus"
    assert learn._seed_ids(svc.conn)
