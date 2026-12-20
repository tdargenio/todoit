"""v3 tracker: steps shared by a series but checked off and planned per repeat, planned steps
on Today/Week, Task/Filing type, priority, the work-this-week view, ending a series, comment edits.
Clock starts Wed 2026-12-16 09:30."""
from datetime import timedelta

QUARTERLY_15 = {"freq": "monthly", "interval": 3, "bymonthday": [15]}
STEPS = [{"text": "Export sales", "lead": 7}, {"text": "Reconcile", "lead": 3}, {"text": "File", "lead": 0}]


def _filing(svc, **kw):
    return svc.task_create(title="Quarterly sales tax", date="2027-01-15", rule=QUARTERLY_15,
                           steps=STEPS, kind="filing", lead_days=7, **kw)


def test_steps_get_ids_and_default_plan_dates(svc):
    t = _filing(svc)
    assert [s["text"] for s in t["steps"]] == ["Export sales", "Reconcile", "File"]
    assert all(s["id"] for s in t["steps"]) and len({s["id"] for s in t["steps"]}) == 3
    assert [s["plan"] for s in t["steps"]] == ["2027-01-08", "2027-01-12", "2027-01-15"]
    assert t["kind"] == "firm" and t["steps_done"] == 0


def test_checking_a_step_only_affects_that_repeat(svc):
    t = _filing(svc)
    sid = t["steps"][0]["id"]
    svc.task_step(id=t["id"], occ="2027-01-15", step_id=sid, done=True)
    assert svc.task_get(id=t["id"], occ="2027-01-15")["steps_done"] == 1
    nxt = svc.task_get(id=t["id"], occ="2027-04-15")
    assert nxt["steps_done"] == 0 and nxt["steps"][0]["plan"] == "2027-04-08"


def test_steps_definitions_are_shared_and_edits_keep_checkoffs(svc):
    t = _filing(svc)
    svc.task_step(id=t["id"], occ="2027-01-15", step_id=t["steps"][0]["id"], done=True)
    t = svc.task_get(id=t["id"], occ="2027-01-15")  # what the panel shows now
    s0 = t["steps"][0]
    new = [dict(s0, text="Export sales from POS")] + t["steps"][1:] + [{"text": "Archive"}]
    svc.task_update(id=t["id"], fields={"steps": new}, occ="2027-01-15")
    a = svc.task_get(id=t["id"], occ="2027-01-15")
    assert a["steps"][0]["text"] == "Export sales from POS" and a["steps"][0]["done"]
    assert len(svc.task_get(id=t["id"], occ="2027-04-15")["steps"]) == 4


def test_update_sends_done_and_plan_for_one_repeat(svc):
    t = _filing(svc)
    steps = [dict(s, done=(i == 1), plan="2027-01-10" if i == 0 else s["plan"]) for i, s in enumerate(t["steps"])]
    svc.task_update(id=t["id"], fields={"steps": steps}, occ="2027-01-15")
    a = svc.task_get(id=t["id"], occ="2027-01-15")
    assert [s["done"] for s in a["steps"]] == [False, True, False]
    assert a["steps"][0]["plan"] == "2027-01-10" and a["steps"][0]["plan_custom"]
    svc.task_step(id=t["id"], occ="2027-01-15", step_id=a["steps"][0]["id"], plan=None)
    assert svc.task_get(id=t["id"], occ="2027-01-15")["steps"][0]["plan"] == "2027-01-08"


def test_planned_steps_show_on_their_day_and_carry_forward(svc, clock):
    t = _filing(svc)
    week = svc.week(start="2027-01-11")
    by_day = {d["date"]: [s["text"] for s in d["steps"]] for d in week["days"]}
    assert by_day["2027-01-12"] == ["Reconcile"] and by_day["2027-01-15"] == ["File"]
    clock.set(clock() + timedelta(days=24))  # Sat 2027-01-09: "Export sales" (Jan 8) was missed
    today = svc.today()
    assert [s["text"] for s in today["steps"]] == ["Export sales"] and today["steps"][0]["late"]
    svc.task_step(id=t["id"], occ="2027-01-15", step_id=t["steps"][0]["id"], done=True)
    assert svc.today()["steps"] == []


def test_finished_repeat_drops_its_steps_from_the_agenda(svc):
    t = _filing(svc)
    svc.task_complete(id=t["id"], occ="2027-01-15")
    ag = svc.steps_agenda(start="2027-01-01", end="2027-01-31")
    assert not any(x["occ"] == "2027-01-15" for v in ag.values() for x in v)


def test_one_time_steps_and_legacy_checkmarks(svc):
    t = svc.task_create(title="Audit", date="2026-12-20",
                        steps=[{"text": "Gather", "lead": 2}, {"text": "Send"}])
    assert t["steps"][0]["plan"] == "2026-12-18" and t["steps"][1]["plan"] is None
    svc.task_step(id=t["id"], step_id=t["steps"][1]["id"], done=True)
    assert svc.task_get(id=t["id"])["steps_done"] == 1
    # rows saved before v3 kept "done" in the definition
    svc.conn.execute("UPDATE items SET steps = ? WHERE id = ?",
                     ('[{"text": "Old", "done": true}]', t["id"]))
    assert svc.task_get(id=t["id"])["steps"][0]["done"] is True


def test_tracker_row_shows_this_repeats_steps_and_next_step(svc):
    t = _filing(svc)
    svc.task_step(id=t["id"], occ="2027-01-15", step_id=t["steps"][0]["id"], done=True)
    r = [x for x in svc.tracker_list() if x["id"] == t["id"]][0]
    assert r["steps_done"] == 1 and r["next_step"]["text"] == "Reconcile" and r["kind"] == "firm"


def test_filters_filings_priority_and_week(svc):
    f = _filing(svc)
    p = svc.task_create(title="Renew license", date="2027-03-01", priority=1)
    svc.task_create(title="Water plants", date="2027-03-03")
    ids = lambda flt, **kw: {r["id"] for r in svc.tracker_list(filter=flt, **kw)}
    assert ids("filings") == {f["id"]}
    assert ids("priority") == {p["id"]}
    assert ids("week", week="2027-01-11") == {f["id"]}            # start work Jan 8, due Jan 15
    assert ids("week", week="2027-01-04") == {f["id"]}            # start-work day falls in that week
    assert f["id"] not in ids("week", week="2026-12-21")
    assert svc.tracker_list()[0]["id"] == p["id"]                  # priority sorts first


def test_week_view_picks_the_repeat_for_that_week(svc):
    f = _filing(svc)
    r = [x for x in svc.tracker_list(filter="week", week="2027-04-12") if x["id"] == f["id"]][0]
    assert r["next_due"] == "2027-04-15" and r["occ"] == "2027-04-15"


def test_weekend_flag(svc):
    svc.task_create(title="Sat thing", date="2026-12-19")
    assert [r for r in svc.tracker_list() if r["title"] == "Sat thing"][0]["weekend"] is True


def test_end_series_keeps_history(svc):
    f = _filing(svc)
    svc.task_complete(id=f["id"], occ="2027-01-15")
    res = svc.task_end_series(id=f["id"], occ="2027-07-15")
    assert res["until"] == "2027-07-14"
    jul = svc.week(start="2027-07-12")["days"]
    assert not any(i["id"] == f["id"] for d in jul for i in d["items"])
    assert svc.task_get(id=f["id"], occ="2027-04-15")["title"] == "Quarterly sales tax"


def test_comment_edit(svc):
    t = svc.task_create(title="X", date="2026-12-20")
    c = svc.comments_add(id=t["id"], text="first")
    e = svc.comments_update(comment_id=c["id"], text="fixed")
    assert e["text"] == "fixed" and e["edited_at"] and e["created_at"] == c["created_at"]


def test_kind_validation(svc):
    t = svc.task_create(title="X", date="2026-12-20")
    assert svc.task_update(id=t["id"], fields={"kind": "filing"})["kind"] == "firm"
    import pytest
    with pytest.raises(ValueError):
        svc.task_update(id=t["id"], fields={"kind": "nonsense"})
