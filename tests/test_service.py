"""Every Service API method's return shape, plus overrides and activity."""
import json
from datetime import datetime

import pytest

from todoit.core import seed
from todoit.core.service import METHODS

OCC_KEYS = {"id", "occ", "title", "category", "time", "date", "done", "recurring", "rule", "rule_text",
            "steps", "steps_done", "notes", "priority", "overdue",
            # v2 (tracker + areas)
            "area", "status", "lead_days", "lead_auto", "start_work", "people", "links", "tags", "reminders", "remind",
            # v3 (Task/Filing type)
            "kind"}
WEEKLY_WED = {"freq": "weekly", "interval": 1, "byweekday": [2], "bymonthday": [], "until": None}


def assert_occ(o):
    assert set(o) == OCC_KEYS, set(o) ^ OCC_KEYS
    assert isinstance(o["done"], bool) and isinstance(o["recurring"], bool)
    assert isinstance(o["overdue"], bool) and isinstance(o["steps_done"], int)
    json.dumps(o)


def actions(svc):
    return [r[0] for r in svc.conn.execute("SELECT action FROM activity ORDER BY id")]


# ---------------------------------------------------------------- dispatch

def test_dispatch_unknown_method(svc):
    with pytest.raises(ValueError):
        svc.dispatch("nope.nothing", {})


def test_dispatch_missing_required(svc):
    with pytest.raises(ValueError):
        svc.dispatch("task.update", {})


def test_dispatch_maps_every_method(svc):
    for name, attr in METHODS.items():
        assert callable(getattr(svc, attr)), name
    required = {"today", "week", "month", "day", "parse", "task.create", "task.update", "task.complete",
                "task.move", "task.delete", "inbox.list", "inbox.add", "inbox.accept", "habits.list",
                "habits.toggle", "habits.create", "notes.list", "notes.pages", "notes.save_page",
                "notes.delete_page", "stickies.save", "insights", "suggestions", "settings.get",
                "settings.set", "license.status", "search", "notes.save_notebook", "habits.delete",
                "data.clear_samples", "task.get", "inbox.split"}
    assert required <= set(METHODS)


def test_dispatch_ignores_unknown_payload_keys(svc):
    o = svc.dispatch("task.create", {"text": "buy milk", "bogus": 1})
    assert o["title"] == "Buy milk"


# ---------------------------------------------------------------- views

def test_today_shape_and_sort(svc):
    svc.task_create(title="No time")
    svc.task_create(title="Late", time="18:00")
    svc.task_create(title="Early", time="07:00")
    svc.task_create(title="Wed thing", date="2026-12-09", rule=WEEKLY_WED, time="12:00")
    t = svc.today()
    assert set(t) == {"date", "greeting", "items", "left", "done", "pct", "pace_text", "steps", "work", "rolled", "past_due", "spans",
                      "meetings", "meeting_day"}
    assert t["date"] == "2026-12-16" and t["greeting"] == "Good morning"
    assert [o["title"] for o in t["items"]] == ["Early", "Wed thing", "Late", "No time"]
    for o in t["items"]:
        assert_occ(o)
    assert t["left"] == 4 and t["done"] == 0 and t["pct"] == 0
    svc.task_complete(id=t["items"][0]["id"], done=True)
    t = svc.today()
    assert t["done"] == 1 and t["left"] == 3 and t["pct"] == 25


@pytest.mark.parametrize("hour,greet", [(6, "Good morning"), (11, "Good morning"), (12, "Good afternoon"),
                                        (16, "Good afternoon"), (17, "Good evening"), (2, "Good evening")])
def test_greeting(svc, clock, hour, greet):
    clock.set(datetime(2026, 12, 16, hour, 0))
    assert svc.today()["greeting"] == greet


def test_today_for_other_date(svc):
    svc.task_create(title="Later", date="2026-12-20")
    t = svc.today(date="2026-12-20")
    assert t["date"] == "2026-12-20" and [o["title"] for o in t["items"]] == ["Later"]


def test_week_shape(svc):
    svc.task_create(title="Pending thing", date=None)
    svc.task_create(title="Fri", date="2026-12-18")
    w = svc.week()
    assert set(w) == {"start", "days", "pending", "ready"}
    assert w["start"] == "2026-12-13"
    assert [d["label"] for d in w["days"]] == ["SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"]
    assert [d["num"] for d in w["days"]] == [13, 14, 15, 16, 17, 18, 19]
    assert [d["is_today"] for d in w["days"]] == [False, False, False, True, False, False, False]
    for d in w["days"]:
        assert set(d) == {"date", "label", "num", "is_today", "items", "steps", "work", "spans", "meetings"}
    assert [o["title"] for o in w["days"][5]["items"]] == ["Fri"]
    assert [o["title"] for o in w["pending"]] == ["Pending thing"]
    assert_occ(w["pending"][0])
    assert svc.week(start="2026-12-23")["start"] == "2026-12-20"  # snaps to Sunday


def test_month_shape(svc):
    svc.task_create(title="Rent", date="2026-12-01",
                    rule={"freq": "monthly", "interval": 1, "bymonthday": [1]})
    m = svc.month(year=2026, month=12)
    assert m["year"] == 2026 and m["month"] == 12
    assert 5 <= len(m["weeks"]) <= 6
    assert m["weeks"][0][0]["date"] == "2026-11-29"  # Sunday-first
    for wk in m["weeks"]:
        assert len(wk) == 7
        for c in wk:
            assert set(c) == {"date", "num", "in_month", "is_today", "items", "meetings"}
    cells = {c["date"]: c for wk in m["weeks"] for c in wk}
    assert cells["2026-12-16"]["is_today"] and not cells["2026-11-29"]["in_month"]
    assert [o["title"] for o in cells["2026-12-01"]["items"]] == ["Rent"]
    # Feb 2026 starts on Sunday and has exactly 4 weeks: padded to 5 rows.
    assert len(svc.month(year=2026, month=2)["weeks"]) == 5
    # Recurring shows in the trailing days from the next month too.
    jan = svc.month(year=2027, month=1)
    assert any(o["title"] == "Rent" for wk in jan["weeks"] for c in wk if c["date"] == "2027-01-01"
               for o in c["items"])


def test_day_shape(svc):
    svc.task_create(title="A", date="2026-12-17")
    d = svc.day(date="2026-12-17")
    assert set(d) == {"date", "items", "meetings"} and d["items"][0]["title"] == "A"


def test_parse_method(svc):
    p = svc.parse(text="call mom tomorrow 6pm")
    assert p["title"] == "Call mom" and p["date"] == "2026-12-17"


# ---------------------------------------------------------------- tasks

def test_create_from_text(svc):
    o = svc.task_create(text="call mom tomorrow 6pm")
    assert_occ(o)
    assert o["title"] == "Call mom" and o["date"] == "2026-12-17" and o["time"] == "18:00"
    assert o["category"] == "People" and o["occ"] is None and not o["recurring"]


def test_create_text_without_date_lands_today_and_null_date_is_pending(svc):
    assert svc.task_create(text="buy milk")["date"] == "2026-12-16"
    assert svc.task_create(text="buy milk", date=None)["date"] is None
    assert svc.dispatch("task.create", {"title": "Thing", "date": None})["date"] is None


def test_create_recurring_from_text(svc):
    o = svc.task_create(text="pay rent every 1st")
    assert o["recurring"] and o["occ"] == "2027-01-01" and o["rule_text"] == "Monthly on the 1st"
    assert o["rule"]["freq"] == "monthly" and o["rule"]["bymonthday"] == [1]


def test_create_requires_title(svc):
    with pytest.raises(ValueError):
        svc.task_create(title="  ")


def test_create_validates_time_and_date(svc):
    with pytest.raises(ValueError):
        svc.task_create(title="x", time="25:00")
    with pytest.raises(ValueError):
        svc.task_create(title="x", date="not-a-date")


def test_task_get(svc):
    t = svc.task_create(title="Budget", date="2026-12-16", rule=WEEKLY_WED)
    g = svc.task_get(id=t["id"])
    assert_occ(g)
    assert g["occ"] == "2026-12-16" and g["rule"] == WEEKLY_WED
    assert svc.task_get(id=t["id"], occ="2026-12-30")["occ"] == "2026-12-30"
    with pytest.raises(ValueError):
        svc.task_get(id=t["id"], occ="2026-12-31")
    with pytest.raises(ValueError):
        svc.task_get(id="missing")
    one = svc.task_create(title="One")
    assert svc.dispatch("task.get", {"id": one["id"]})["occ"] is None


def test_update(svc):
    t = svc.task_create(title="Draft", date="2026-12-16")
    o = svc.task_update(id=t["id"], fields={"title": "Draft v2", "time": "10:00", "notes": "n",
                                            "steps": [{"text": "a", "done": True}, {"text": "b", "done": False}],
                                            "priority": 1, "category": "Focus"})
    assert_occ(o)
    assert o["title"] == "Draft v2" and o["time"] == "10:00" and o["steps_done"] == 1 and o["priority"] == 1
    with pytest.raises(ValueError):
        svc.task_update(id=t["id"], fields={"done_at": "x"})


def test_update_make_recurring_and_back(svc):
    t = svc.task_create(title="Gym", date="2026-12-16")
    o = svc.task_update(id=t["id"], fields={"rule": {"freq": "weekly"}})
    assert o["recurring"] and o["rule_text"] == "Every Wednesday"
    o = svc.task_update(id=t["id"], fields={"date": "2026-12-18"})
    assert o["rule_text"] == "Every Friday" and o["occ"] == "2026-12-18"
    o = svc.task_update(id=t["id"], fields={"rule": None})
    assert not o["recurring"] and o["occ"] is None and o["rule"] is None


def test_complete_one_off_and_activity(svc):
    t = svc.task_create(title="X")
    o = svc.task_complete(id=t["id"], done=True)
    assert o["done"]
    svc.task_complete(id=t["id"], done=True)  # no-op, no duplicate activity
    o = svc.task_complete(id=t["id"], done=False)
    assert not o["done"]
    assert actions(svc) == ["create", "complete", "uncomplete"]


def test_complete_recurring_occurrence(svc):
    t = svc.task_create(title="Budget", date="2026-12-16", rule=WEEKLY_WED)
    o = svc.task_complete(id=t["id"], occ="2026-12-23", done=True)
    assert o["done"] and o["occ"] == "2026-12-23"
    assert svc.today()["items"][0]["done"] is False  # this week's occurrence untouched
    with pytest.raises(ValueError):
        svc.task_complete(id=t["id"], occ="2026-12-24", done=True)
    # default occ = today's / next occurrence
    assert svc.task_complete(id=t["id"], done=True)["occ"] == "2026-12-16"


def test_move_one_off(svc):
    t = svc.task_create(title="X")
    o = svc.task_move(id=t["id"], to="2026-12-19")
    assert o["date"] == "2026-12-19"
    o = svc.task_move(id=t["id"], to=None)
    assert o["date"] is None
    assert [p["id"] for p in svc.week()["pending"]] == [t["id"]]
    assert actions(svc) == ["create", "move", "move"]


def test_move_recurring_occurrence_override(svc):
    t = svc.task_create(title="Budget", date="2026-12-16", rule=WEEKLY_WED)
    o = svc.task_move(id=t["id"], occ="2026-12-23", to="2026-12-24")
    assert o["occ"] == "2026-12-23" and o["date"] == "2026-12-24"
    w = svc.week(start="2026-12-21")
    by_day = {d["date"]: [x["id"] for x in d["items"]] for d in w["days"]}
    assert by_day["2026-12-23"] == [] and by_day["2026-12-24"] == [t["id"]]
    # Completing the moved occurrence marks it done on its new day.
    svc.task_complete(id=t["id"], occ="2026-12-23", done=True)
    assert svc.day(date="2026-12-24")["items"][0]["done"]
    # Moved across a week boundary: shows in the destination week only.
    svc.task_move(id=t["id"], occ="2026-12-30", to="2027-01-04")
    assert not [x for d in svc.week(start="2026-12-28")["days"] for x in d["items"]
                if x["date"] == "2026-12-30"]
    assert [x["occ"] for x in svc.day(date="2027-01-04")["items"]] == ["2026-12-30"]
    # Moving back to its own date removes the override.
    svc.task_move(id=t["id"], occ="2026-12-30", to="2026-12-30")
    assert [x["id"] for x in svc.day(date="2026-12-30")["items"]] == [t["id"]]


def test_move_recurring_occurrence_to_pending_spins_off(svc):
    t = svc.task_create(title="Budget", date="2026-12-16", rule=WEEKLY_WED)
    o = svc.task_move(id=t["id"], occ="2026-12-16", to=None)
    assert not o["recurring"] and o["date"] is None and o["title"] == "Budget" and o["id"] != t["id"]
    assert svc.today()["items"] == []
    assert [p["id"] for p in svc.week()["pending"]] == [o["id"]]
    assert [x["occ"] for x in svc.day(date="2026-12-23")["items"]] == ["2026-12-23"]


def test_skip_occurrence(svc):
    t = svc.task_create(title="Budget", date="2026-12-16", rule=WEEKLY_WED)
    assert svc.dispatch("task.skip", {"id": t["id"], "occ": "2026-12-23"}) is True
    assert svc.day(date="2026-12-23")["items"] == []
    assert len(svc.day(date="2026-12-30")["items"]) == 1


def test_overdue(svc, clock):
    t = svc.task_create(title="Old", date="2026-12-10")
    assert svc.task_get(id=t["id"])["overdue"] is True
    r = svc.task_create(title="Daily", date="2026-12-14", rule={"freq": "daily"})
    days = {d["date"]: d["items"] for d in svc.week()["days"]}
    assert days["2026-12-15"][0]["overdue"] is True
    assert days["2026-12-16"][0]["overdue"] is False
    svc.task_complete(id=r["id"], occ="2026-12-15", done=True)
    days = {d["date"]: d["items"] for d in svc.week()["days"]}
    assert days["2026-12-15"][0]["overdue"] is False


def test_delete(svc):
    t = svc.task_create(title="X")
    assert svc.task_delete(id=t["id"]) is True
    assert svc.today()["items"] == []
    with pytest.raises(ValueError):
        svc.task_get(id=t["id"])
    assert actions(svc) == ["create", "delete"]


def test_activity_row_fields(svc, clock):
    t = svc.task_create(title="Pay rent", date="2026-12-16", time="10:00", category="Money")
    svc.task_complete(id=t["id"], done=True)
    r = svc.conn.execute("SELECT * FROM activity WHERE action='complete'").fetchone()
    assert r["item_id"] == t["id"] and r["ts"] == "2026-12-16T09:30:00" and r["date"] == "2026-12-16"
    assert r["hour"] == 9 and r["weekday"] == 2 and r["category"] == "Money" and r["planned_time"] == "10:00"


# ---------------------------------------------------------------- search

def test_search(svc):
    svc.task_create(title="Buy milk")
    svc.task_create(title="Other", notes="remember the MILK")
    rec = svc.task_create(title="Milk delivery", date="2026-12-16", rule={"freq": "daily"})
    gone = svc.task_create(title="milk gone")
    svc.task_delete(id=gone["id"])
    nb = svc.notes_save_notebook(name="Kitchen")
    svc.notes_save_page(notebook_id=nb["id"], title="Shopping", lines=[{"text": "oat milk", "done": False}])
    svc.notes_save_page(notebook_id=nb["id"], title="Milk recipes", lines=[])
    svc.notes_save_page(notebook_id=nb["id"], title="Nothing", lines=["bread"])
    res = svc.search(q="MiLk")
    assert set(res) == {"tasks", "pages"}
    titles = sorted(o["title"] for o in res["tasks"])
    assert titles == ["Buy milk", "Milk delivery", "Other"]
    for o in res["tasks"]:
        assert_occ(o)
    recs = [o for o in res["tasks"] if o["id"] == rec["id"]]
    assert len(recs) == 1 and recs[0]["occ"] is None
    assert sorted(p["title"] for p in res["pages"]) == ["Milk recipes", "Shopping"]
    for p in res["pages"]:
        assert set(p) == {"id", "notebook_id", "title"} and p["notebook_id"] == nb["id"]
    assert svc.search(q="") == {"tasks": [], "pages": []}


def test_search_limits(svc):
    for i in range(25):
        svc.task_create(title=f"Task {i}")
    nb = svc.notes_save_notebook(name="N")
    for i in range(12):
        svc.notes_save_page(notebook_id=nb["id"], title=f"Task page {i}", lines=[])
    res = svc.dispatch("search", {"q": "task"})
    assert len(res["tasks"]) == 20 and len(res["pages"]) == 10


# ---------------------------------------------------------------- inbox

def test_inbox_flow(svc):
    e = svc.inbox_add(text="renew passport")
    assert set(e) == {"id", "title", "category", "suggestion"}
    assert set(e["suggestion"]) == {"date", "label", "icon", "basis"}
    assert e["title"] == "Renew passport" and e["category"] == "Errand"
    e2 = svc.inbox_add(text="call sam friday")
    assert e2["suggestion"]["date"] == "2026-12-18" and e2["suggestion"]["label"] == "Friday"
    lst = svc.inbox_list()
    assert [x["id"] for x in lst] == [e["id"], e2["id"]]
    # Inbox items stay out of views until accepted.
    assert all(o["id"] != e2["id"] for d in svc.week()["days"] for o in d["items"])
    assert svc.week()["pending"] == []
    assert svc.inbox_accept(id=e["id"]) == 1
    assert svc.task_get(id=e["id"])["date"] == e["suggestion"]["date"]
    assert svc.dispatch("inbox.accept", {"all": True}) == 1
    assert svc.inbox_list() == []
    assert svc.task_get(id=e2["id"])["date"] == "2026-12-18"


def test_inbox_suggestion_prefers_lightest_day(svc):
    for _ in range(3):
        svc.task_create(title="busy", date="2026-12-16")
    e = svc.inbox_add(text="xyzzy")
    assert e["suggestion"]["date"] == "2026-12-17" and e["suggestion"]["label"] == "Tomorrow"


def test_inbox_accept_requires_args(svc):
    with pytest.raises(ValueError):
        svc.inbox_accept()


# ---------------------------------------------------------------- habits

def test_habits(svc, clock):
    h = svc.habits_create(name="Drink water", icon="ti-glass-full", category="Health")
    assert set(h) == {"id", "name", "icon", "category", "week", "streak", "pct30"}
    assert h["week"] == [False] * 7 and h["streak"] == 0 and h["pct30"] == 0
    h = svc.habits_toggle(id=h["id"])
    assert h["week"][2] is True and h["streak"] == 1 and h["pct30"] == 100
    svc.habits_toggle(id=h["id"], date="2026-12-15")
    h = svc.habits_toggle(id=h["id"], date="2026-12-14")
    assert h["streak"] == 3 and h["week"][:3] == [True, True, True]
    h = svc.habits_toggle(id=h["id"])  # untoggle today: streak still counts through yesterday
    assert h["streak"] == 2
    assert [x["id"] for x in svc.habits_list()] == [h["id"]]
    assert svc.habits_delete(id=h["id"]) is True
    assert svc.habits_list() == []
    with pytest.raises(ValueError):
        svc.habits_toggle(id=h["id"])


def test_habit_pct30_uses_days_since_created(svc, clock):
    h = svc.habits_create(name="Read")
    clock.set(datetime(2026, 12, 19, 9))  # 4 days alive
    svc.habits_toggle(id=h["id"], date="2026-12-16")
    h = svc.habits_toggle(id=h["id"], date="2026-12-19")
    assert h["pct30"] == 50
    assert h["category"] == "Focus" and h["icon"] == "ti-circle-check"


# ---------------------------------------------------------------- notes

def test_notes(svc):
    nb = svc.notes_save_notebook(name="Personal", color="#FBF3D5")
    assert nb == {"id": nb["id"], "name": "Personal", "color": "#FBF3D5", "count": 0}
    nb2 = svc.dispatch("notes.save_notebook", {"id": nb["id"], "name": "Mine"})
    assert nb2["id"] == nb["id"] and nb2["name"] == "Mine" and nb2["color"] == "#FBF3D5"
    p = svc.notes_save_page(notebook_id=nb["id"], title="Hello", lines=[{"text": "a", "done": True}, "b"])
    assert p == {"id": p["id"], "title": "Hello", "lines": [{"text": "a", "done": True},
                                                            {"text": "b", "done": False}], "paper": "lined"}
    p2 = svc.notes_save_page(id=p["id"], notebook_id=nb["id"], title="Hello 2", lines=[], paper="grid")
    assert p2["id"] == p["id"] and p2["paper"] == "grid"
    assert svc.notes_pages(notebook_id=nb["id"]) == [p2]
    s = svc.stickies_save(text="Hi", color="#FBE38E")
    assert set(s) == {"id", "text", "color"}
    s2 = svc.stickies_save(id=s["id"], text="Hey", color="#A8E6CF")
    assert s2 == {"id": s["id"], "text": "Hey", "color": "#A8E6CF"}
    lst = svc.notes_list()
    assert lst["notebooks"] == [{"id": nb["id"], "name": "Mine", "color": "#FBF3D5", "count": 1}]
    assert lst["stickies"] == [s2]
    assert svc.notes_delete_page(id=p["id"]) is True
    assert svc.notes_pages(notebook_id=nb["id"]) == []
    assert svc.dispatch("stickies.delete", {"id": s["id"]}) is True
    with pytest.raises(ValueError):
        svc.notes_save_page(notebook_id="missing", title="x", lines=[])
    with pytest.raises(ValueError):
        svc.notes_save_notebook(name="")


# ---------------------------------------------------------------- settings / license / learning

def test_settings(svc):
    assert svc.settings_get(key="theme") is None
    assert svc.settings_set(key="theme", value={"name": "Aurora"}) == {"name": "Aurora"}
    assert svc.dispatch("settings.get", {"key": "theme"}) == {"name": "Aurora"}


def test_license_status_shape(svc):
    s = svc.license_status()
    assert set(s) == {"state", "days_left", "price"}
    assert s["state"] in {"trial", "active", "expired", "dev"} and s["price"] == "$4.99/month"


def test_insights_and_suggestions_shapes_empty(svc):
    i = svc.insights()
    assert set(i) == {"completed", "on_time_pct", "best_day", "longest_streak", "heatmap", "hours"}
    assert len(i["heatmap"]) == 182 and len(i["hours"]) == 24 and i["completed"] == 0
    assert svc.suggestions() == []


# ---------------------------------------------------------------- pace text

def test_pace_text_fresh_start(svc):
    assert svc.today()["pace_text"] == "A fresh start. Capture your first thing below."
    seed.seed(svc)
    assert svc.today()["pace_text"] == "A fresh start. Capture your first thing below."
    svc.task_create(title="Mine")
    assert "Nothing checked off yet" in svc.today()["pace_text"]


def test_pace_text_uses_real_history(svc, clock):
    # 2 completions a day for 10 days
    for day in range(6, 16):
        clock.set(datetime(2026, 12, day, 10))
        for i in range(2):
            t = svc.task_create(title=f"t{day}{i}")
            svc.task_complete(id=t["id"], done=True)
    clock.set(datetime(2026, 12, 16, 9))
    svc.task_create(title="today one")
    txt = svc.today()["pace_text"]
    assert "2 a day" in txt
    t = svc.task_create(title="today two")
    svc.task_complete(id=t["id"], done=True)
    t = svc.task_create(title="today three")
    svc.task_complete(id=t["id"], done=True)
    assert svc.today()["pace_text"].startswith("2 done today")


# ---------------------------------------------------------------- samples

def test_clear_samples_keeps_user_data(svc):
    assert seed.seed(svc) is True
    assert seed.seed(svc) is False  # only once
    mine = svc.task_create(title="My own task")
    my_nb = svc.notes_save_notebook(name="Work")
    my_h = svc.habits_create(name="Stretch")
    t = svc.today()
    assert len(t["items"]) == 4  # 2 teaching tasks + recurring example + mine
    n = svc.dispatch("data.clear_samples", {})
    assert n == 4 + 1 + 1 + 1 + 2  # items, habit, page, notebook, stickies
    assert [o["id"] for o in svc.today()["items"]] == [mine["id"]]
    assert [h["id"] for h in svc.habits_list()] == [my_h["id"]]
    notes = svc.notes_list()
    assert [nb["id"] for nb in notes["notebooks"]] == [my_nb["id"]] and notes["stickies"] == []
    assert svc.data_clear_samples() == 0
