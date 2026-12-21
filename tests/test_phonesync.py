"""Phone sync: the snapshot the phone reads and the actions it sends back. A folder plays the cloud."""
import json

import pytest

from todoit import m365, phonehub
from todoit.core import phonesync


@pytest.fixture
def cloud(tmp_path):
    return tmp_path / "cloud"


@pytest.fixture
def hub(svc, tmp_path, cloud):
    h = phonehub.PhoneHub(svc, m365.FakeM365(tmp_path / "data", name="phone", scopes=phonehub.PHONE_SCOPES), "24.0.15")
    h.use_folder(str(cloud))
    return h


def snap(cloud):
    return json.loads((cloud / phonesync.SNAPSHOT).read_text(encoding="utf-8"))


def send(cloud, name, *ops):
    d = cloud / phonesync.OPS_DIR
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_text(json.dumps({"phone": "iphone-test", "ops": list(ops)}), encoding="utf-8")


def test_snapshot_has_two_weeks_with_repeats_worked_out(svc, hub, cloud):
    svc.capture("Call Mom tomorrow 3pm")
    svc.capture("Water the plants every Sunday")
    hub.sync_now()
    s = snap(cloud)
    assert s["v"] == phonesync.SNAPSHOT_VERSION and s["today"] == "2026-12-16"
    assert len(s["days"]) == phonesync.DAYS
    titles = {d["date"]: [i["title"] for i in d["items"]] for d in s["days"]}
    assert "Call Mom" in titles["2026-12-17"]
    assert "Water the plants" in titles["2026-12-20"] and "Water the plants" in titles["2026-12-27"]
    assert (cloud / phonesync.HUB).exists()


def test_phone_capture_is_parsed_on_the_computer(svc, hub, cloud):
    send(cloud, "p1-1.json", phonesync.new_op("capture", text="Pay rent every Friday at 9am"))
    out = hub.sync_now()
    assert any(e.get("type") == "changed" for e in out["events"])
    items = [o for d in snap(cloud)["days"] for o in d["items"] if o["title"] == "Pay rent"]
    assert items and items[0]["time"] == "09:00" and items[0]["recurring"]
    assert not list((cloud / phonesync.OPS_DIR).glob("*.json"))  # applied files are removed


def test_complete_and_habit_from_phone(svc, hub, cloud):
    t = svc.capture("Buy milk")["tasks"][0]
    h = svc.habits_create("Drink water")
    send(cloud, "p1-2.json", phonesync.new_op("complete", id=t["id"], occ=t.get("occ"), done=True),
         phonesync.new_op("habit", id=h["id"], date="2026-12-16", on=True))
    hub.sync_now()
    s = snap(cloud)
    today = s["days"][0]["items"]
    assert [i for i in today if i["title"] == "Buy milk"][0]["done"]
    assert s["habits"][0]["done_today"] and s["habits"][0]["log"][-1]


def test_same_task_ticked_unticked_ticked_again_all_apply(svc, hub, cloud):
    t = svc.capture("Buy milk")["tasks"][0]
    for n, done in enumerate([True, False, True]):
        send(cloud, f"t{n}.json", phonesync.new_op("complete", id=t["id"], occ=t.get("occ"), done=done))
        hub.sync_now()
        item = [i for i in snap(cloud)["days"][0]["items"] if i["title"] == "Buy milk"][0]
        assert item["done"] is done
    op = phonesync.new_op("complete", id=t["id"], done=True)
    assert op["id"] == t["id"] and op["oid"] != t["id"]


def test_resent_batch_is_not_applied_twice(svc, hub, cloud):
    h = svc.habits_create("Read")
    op = phonesync.new_op("habit", id=h["id"], date="2026-12-16", on=True)
    send(cloud, "a.json", op)
    hub.sync_now()
    send(cloud, "b.json", op)          # the phone sent it again (e.g. no network ack)
    hub.sync_now()
    assert snap(cloud)["habits"][0]["done_today"]
    cap = phonesync.new_op("capture", text="Renew passport")
    send(cloud, "c.json", cap)
    hub.sync_now()
    send(cloud, "d.json", cap)
    hub.sync_now()
    assert sum(1 for i in svc.inbox_list() + svc.today()["items"] if i["title"] == "Renew passport") == 1


def test_bad_or_stale_actions_never_block(svc, hub, cloud):
    (cloud / phonesync.OPS_DIR).mkdir(parents=True)
    (cloud / phonesync.OPS_DIR / "junk.json").write_text("not json", encoding="utf-8")
    send(cloud, "gone.json", phonesync.new_op("complete", id="no-such-task", done=True))
    hub.sync_now()
    assert not list((cloud / phonesync.OPS_DIR).glob("*.json"))
    assert hub.status()["error"] is None


def test_reminders_for_timed_and_advance(svc, hub, cloud):
    t = svc.capture("Dentist tomorrow 2pm")["tasks"][0]
    svc.task_update(t["id"], {"remind": True, "reminders": [3]})
    svc.capture("Quarterly taxes on Dec 22")
    hub.sync_now()
    rs = snap(cloud)["reminders"]
    assert any(r["title"] == "Dentist" and r["at"] == "2026-12-17T14:00" for r in rs)
    assert all(r["at"] > "2026-12-16T09:30" for r in rs)       # nothing in the past


def test_unchanged_snapshot_is_not_uploaded_again(svc, hub, cloud):
    hub.sync_now()
    first = (cloud / phonesync.SNAPSHOT).stat().st_mtime_ns
    (cloud / phonesync.SNAPSHOT).write_text("{}", encoding="utf-8")   # if it were re-sent, this would be replaced
    hub.sync_now()
    assert (cloud / phonesync.SNAPSHOT).read_text(encoding="utf-8") == "{}"
    svc.capture("Something new")
    hub.sync_now()
    assert snap(cloud)["v"] == 1 and first


def test_onedrive_needs_its_own_sign_in(svc, tmp_path):
    h = phonehub.PhoneHub(svc, m365.FakeM365(tmp_path / "data", name="phone", scopes=phonehub.PHONE_SCOPES))
    assert not h.status()["on"]
    evs = h.apply_sign_in(phonehub.run(h.net_sign_in, None))
    assert h.status()["on"] and h.status()["via"] == "onedrive"
    assert any(e.get("type") == "toast" for e in evs)
    assert (tmp_path / "data" / "phone.bin").exists() and not (tmp_path / "data" / "m365.bin").exists()


def test_calendar_covers_this_month_and_next(svc, hub, cloud):
    svc.capture("Dentist January 12 at 2pm")
    svc.task_create(title="Lunch", date="2026-12-03")
    hub.sync_now()
    cal = snap(cloud)["cal"]
    assert cal["start"] == "2026-12-01" and cal["end"] == "2027-01-31"
    assert [i["title"] for i in cal["days"]["2027-01-12"]] == ["Dentist"]
    assert cal["days"]["2027-01-12"][0]["time"] == "14:00"
    assert "Lunch" in [i["title"] for i in cal["days"]["2026-12-03"]]   # earlier this month too


def test_brain_dump_becomes_separate_items(svc, hub, cloud):
    dump = "Call the bank tomorrow\nBuy stamps\nsomeday learn piano"
    send(cloud, "d.json", phonesync.new_op("capture", text=dump, split=True))
    hub.sync_now()
    s = snap(cloud)
    titles = [i["title"] for d in s["days"] for i in d["items"]]
    assert "Call the bank" in titles and "Buy stamps" in titles
    assert "learn piano" in [i["title"].lower() for i in s["inbox"]]


def _page(svc, title="Trip", text=("tent", "stove")):
    nb = svc.notes_save_notebook("Plans")
    p = svc.notes_save_page(nb["id"], title, [{"text": x, "done": False} for x in text])
    return nb, p


def _pages(cloud):
    return {p["id"]: p for p in snap(cloud)["notes"]["pages"]}


def test_note_edited_and_written_on_the_phone(svc, hub, cloud):
    nb, p = _page(svc)
    hub.sync_now()
    seen = _pages(cloud)[p["id"]]
    base = {"title": seen["title"], "lines": seen["lines"]}
    new = [{"text": "tent", "done": True}, {"text": "stove", "done": False}, {"text": "maps", "done": False}]
    send(cloud, "n1.json", phonesync.new_op("note", id=p["id"], title="Trip", lines=new, base=base),
         phonesync.new_op("note", id="newpage", nb=nb["id"], title="Ideas", lines=[{"text": "kayak", "done": False}]))
    hub.sync_now()
    got = _pages(cloud)
    assert got[p["id"]]["lines"] == new
    assert got["newpage"]["title"] == "Ideas" and got["newpage"]["nb"] == nb["id"]


def test_note_changed_on_both_keeps_both(svc, hub, cloud):
    nb, p = _page(svc)
    base = {"title": p["title"], "lines": p["lines"]}
    svc.notes_save_page(nb["id"], "Trip", ["computer words"], None, p["id"])
    first = [{"text": "phone words", "done": False}]
    send(cloud, "n1.json", phonesync.new_op("note", id=p["id"], title="Trip", lines=first, base=base))
    hub.sync_now()
    second = first + [{"text": "more", "done": False}]      # still typing in the same phone page
    send(cloud, "n2.json", phonesync.new_op("note", id=p["id"], title="Trip", lines=second,
                                            base={"title": "Trip", "lines": first}))
    hub.sync_now()
    got = _pages(cloud)
    assert got.pop(p["id"])["lines"] == [{"text": "computer words", "done": False}]
    mine = [x for x in got.values() if x["title"] == "Trip" + phonesync.FROM_PHONE]
    assert len(mine) == 1 and mine[0]["lines"] == second


def test_note_deleted_on_the_computer_is_not_lost(svc, hub, cloud):
    _, p = _page(svc)
    svc.notes_delete_page(p["id"])
    send(cloud, "n1.json", phonesync.new_op("note", id=p["id"], nb="gone", title="Trip",
         lines=[{"text": "keep me", "done": False}], base={"title": p["title"], "lines": p["lines"]}))
    hub.sync_now()
    assert _pages(cloud)[p["id"]]["lines"][0]["text"] == "keep me"


def test_long_page_is_marked_partial(svc, hub, cloud):
    _, p = _page(svc, text=["x" * 5000] * 6)
    hub.sync_now()
    got = _pages(cloud)[p["id"]]
    assert got["partial"] and len(got["lines"]) < 6


def test_applied_actions_are_acknowledged_even_when_nothing_changed(svc, hub, cloud):
    hub.sync_now()
    op = phonesync.new_op("complete", id="no-such-task", done=True)
    send(cloud, "gone.json", op)
    hub.sync_now()
    assert op["oid"] in snap(cloud)["acked"]       # the phone can stop waiting for it


def test_reminders_say_which_task(svc, hub, cloud):
    svc.capture("Call Mom tomorrow 3pm remind me")
    t = svc._range(svc.today_date(), svc.today_date().replace(day=20))
    item = [i for d in t.values() for i in d if i["title"].startswith("Call Mom")][0]
    svc.task_update(item["id"], {"remind": True})
    hub.sync_now()
    assert snap(cloud)["reminders"][0]["id"] == item["id"]
