"""Brain dumps that belong to a task on the tracker become its steps; repeats can have one-off steps."""
from todoit.core import linker

MONTHLY = {"freq": "monthly", "interval": 1, "bymonthday": [28]}


def _monthly(svc, title="Monthly compliance report"):
    return svc.task_create(title=title, date="2026-12-28", rule=MONTHLY, steps=["Gather documents", "Submit"])


def test_matcher_handles_shorthand_typos_and_left_out_words():
    c = [("1", "Monthly compliance report"), ("2", "Vendor audit"), ("3", "Monthly sales report")]
    for note in ["compliance rpt: get Dana's sign-off", "get Dana sign off on the complaince report"]:
        r = linker.match(note, c)
        assert r[0]["id"] == "1" and linker.verdict(r) == "auto"
    assert linker.step_text("compliance rpt: get Dana's sign-off", "Monthly compliance report") == "Get Dana's sign-off"
    assert linker.verdict(linker.match("buy milk", c)) is None
    assert linker.verdict(linker.match("monthly report fix", c)) is None  # only common words: not enough


def test_clear_brain_dump_becomes_a_step_of_this_occurrence_only(svc):
    t = _monthly(svc)
    r = svc.inbox_add(text="compliance rpt: get Dana's sign-off")
    assert r["count"] == 0 and r["linked"][0]["task"] == "Monthly compliance report"
    assert svc.inbox_list() == []
    now = svc.task_get(id=t["id"], occ="2026-12-28")["steps"]
    assert [s["text"] for s in now] == ["Gather documents", "Submit", "Get Dana's sign-off"]
    assert now[-1]["extra"] and now[-1]["of"] == 3
    nxt = svc.task_get(id=t["id"], occ="2027-01-28")["steps"]
    assert [s["text"] for s in nxt] == ["Gather documents", "Submit"]  # next month is unchanged
    svc.task_step(id=t["id"], occ="2026-12-28", step_id=now[-1]["id"], done=True)
    assert svc.task_get(id=t["id"], occ="2026-12-28")["steps"][-1]["done"]


def test_undo_puts_the_note_back(svc):
    t = _monthly(svc)
    ln = svc.inbox_add(text="compliance report: fix tab 3")["linked"][0]
    svc.task_unmake_step(id=t["id"], step_id=ln["step_id"], src_id=ln["src_id"])
    assert [i["title"] for i in svc.inbox_list()] == [ln["note"]]
    assert len(svc.task_get(id=t["id"], occ="2026-12-28")["steps"]) == 2


def test_unsure_match_is_suggested_and_can_be_dismissed(svc):
    svc.task_create(title="Quarterly sales tax filing", date="2026-12-30")
    svc.task_create(title="Monthly sales report", date="2026-12-30")
    e = svc.inbox_add(text="sales tax - pull Q4 invoices")
    assert e["match"]["verdict"] == "ask" and e["match"]["title"] == "Quarterly sales tax filing"
    assert e["match"]["step"] == "Pull Q4 invoices"
    svc.inbox_nolink(id=e["id"])
    assert "match" not in svc.inbox_list()[0]


def test_accepting_a_suggestion_on_a_one_time_task_adds_a_normal_step(svc):
    t = svc.task_create(title="Vendor audit", date="2026-12-30", steps=["Pull invoices"])
    svc.settings_set(key="autolink", value=False)
    e = svc.inbox_add(text="vendor audit need W-9 from Acme")
    assert e["match"]["verdict"] == "auto"
    svc.task_make_step(id=e["id"], to=e["match"]["id"], text=e["match"]["step"])
    steps = svc.task_get(id=t["id"])["steps"]
    assert [s["text"] for s in steps] == ["Pull invoices", "Need W-9 from Acme"] and "extra" not in steps[-1]


def test_note_that_only_names_the_task_is_flagged_as_already_tracked(svc):
    svc.task_create(title="Vendor audit", date="2026-12-30")
    e = svc.inbox_add(text="vendor audit")
    assert e["match"]["verdict"] == "same" and svc.inbox_list()


def test_one_off_steps_edit_remove_and_show_on_the_agenda(svc):
    t = _monthly(svc)
    x = svc.step_add(id=t["id"], occ="2026-12-28", text="Redo Q4 accrual", plan="2026-12-22")
    assert x["extra"]
    agenda = svc.steps_agenda(start="2026-12-22")
    assert any(s["text"] == "Redo Q4 accrual" for s in agenda["2026-12-22"])
    svc.step_edit(id=t["id"], step_id=x["step_id"], text="Redo Q4 accrual (Dana)", firm=True)
    s = svc.task_get(id=t["id"], occ="2026-12-28")["steps"][-1]
    assert s["text"] == "Redo Q4 accrual (Dana)" and s["firm"]
    assert svc.step_remove(id=t["id"], step_id=x["step_id"])
    assert len(svc.task_get(id=t["id"], occ="2026-12-28")["steps"]) == 2


def test_one_off_step_becomes_standard_in_date_order(svc):
    t = svc.task_create(title="FL PMIR", date="2027-01-01", lead_days=21,
                        rule={"freq": "monthly", "interval": 1, "bymonthday": [1]},
                        steps=[{"text": "Pull data", "lead": 14}, {"text": "Submit", "lead": 0}])
    x = svc.step_add(id=t["id"], occ="2027-01-01", text="Update python script", plan="2026-12-25")
    svc.task_step(id=t["id"], occ="2027-01-01", step_id=x["step_id"], done=True)
    r = svc.step_promote(id=t["id"], step_id=x["step_id"])
    assert r["promoted"] == {"step_id": x["step_id"], "lead": 7, "position": 2}
    now = svc.task_get(id=t["id"], occ="2027-01-01")["steps"]
    assert [s["text"] for s in now] == ["Pull data", "Update python script", "Submit"]
    assert now[1]["done"] and now[1]["plan"] == "2026-12-25" and not now[1].get("extra")
    nxt = svc.task_get(id=t["id"], occ="2027-02-01")["steps"]
    assert [s["text"] for s in nxt] == ["Pull data", "Update python script", "Submit"]
    assert nxt[1]["plan"] == "2027-01-25" and not nxt[1]["done"]


def test_note_naming_task_mid_sentence_becomes_a_clean_step(svc):
    t = svc.task_create(title="FL PMIR", date="2027-01-01", rule={"freq": "monthly", "interval": 1, "bymonthday": [1]})
    r = svc.inbox_add(text="Need to update fl pmir python")
    assert r["linked"][0]["text"] == "Update python" and r["linked"][0]["id"] == t["id"]


def test_one_capture_box_schedules_links_or_holds(svc):
    t = _monthly(svc)
    r = svc.capture(text="call Sam tomorrow 3pm, renew passport someday, compliance rpt: fix tab 3")
    assert [x["title"] for x in r["tasks"]] == ["Call Sam"] and r["tasks"][0]["time"] == "15:00"
    assert [x["title"] for x in r["inbox"]] == ["Renew passport"]
    assert r["linked"][0]["id"] == t["id"] and r["linked"][0]["text"] == "Fix tab 3"
    assert [i["title"] for i in svc.inbox_list()] == ["Renew passport"]


def test_dated_capture_that_might_belong_to_a_task_asks(svc):
    svc.task_create(title="Quarterly sales tax filing", date="2026-12-30")
    svc.task_create(title="Monthly sales report", date="2026-12-30")
    r = svc.capture(text="sales tax pull Q4 invoices tomorrow")
    assert r["tasks"][0]["match"]["title"] == "Quarterly sales tax filing"
