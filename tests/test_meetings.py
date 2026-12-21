"""Outlook meetings on the pages and on tasks. No real account or network is used.
The clock is Wednesday 2026-12-16, 09:30."""
import json

import pytest

from todoit import m365, phonehub
from todoit.core.phonesync import build_snapshot
from todoit.m365 import meeting
from todoit.mailhub import MailHub, run

QUARTERLY = {"freq": "monthly", "interval": 3, "bymonthday": [31]}


@pytest.fixture
def hub(svc, tmp_path):
    h = MailHub(svc, m365.FakeM365(tmp_path / "data"), lambda e: None, tmp_path / "data" / "dropped")
    h.m.events = [
        meeting("budget", "Budget planning", "2026-12-16", "11:00", 60),
        meeting("rev", "Riverside close review", "2026-12-17", "14:00", 60, "close"),
        meeting("rev2", "Riverside close review", "2026-12-24", "14:00", 60, "close"),
        meeting("rev3", "Riverside close review", "2027-01-28", "14:00", 60, "close"),
        meeting("off", "Office closed", "2026-12-18"),
    ]
    return h


def on(h):
    h.apply_sign_in(run(h.net_sign_in, None, False, True), cal=True)
    return pull(h)


def pull(h, quiet=True):
    return h.apply_calendar(run(h.net_calendar, *h.calendar_window()), quiet)


def subjects(ms):
    return [m["subject"] for m in ms]


def test_off_until_switched_on(svc, hub):
    hub.apply_sign_in(run(hub.net_sign_in, None))  # connected for email only
    st = hub.status()
    assert st["signed_in"] and not st["cal_on"] and not st["can_cal"]
    assert hub.calendar_window() is None and svc.today()["meetings"] == []


def test_meetings_show_on_every_page(svc, hub):
    evs = on(hub)
    assert {"type": "changed"} in evs and hub.status()["cal_on"]
    t = svc.today()
    assert subjects(t["meetings"]) == ["Budget planning"] and t["items"] == [] and t["left"] == 0  # not a task
    week = {d["date"]: subjects(d["meetings"]) for d in svc.week()["days"]}
    assert week["2026-12-17"] == ["Riverside close review"] and week["2026-12-18"] == ["Office closed"]
    month = {c["date"]: subjects(c["meetings"]) for w in svc.month(2026, 12)["weeks"] for c in w}
    assert month["2026-12-24"] == ["Riverside close review"]
    assert subjects(svc.day("2026-12-17")["meetings"]) == ["Riverside close review"]
    assert not any(e["type"] == "changed" for e in pull(hub))  # nothing new: the page isn't redrawn


def test_day_summary_and_free_time(svc, hub, clock):
    hub.m.events = [meeting("a", "A", "2026-12-16", "10:00", 60), meeting("b", "B", "2026-12-16", "10:30", 60),
                    meeting("c", "C", "2026-12-16", "15:00", 30), meeting("d", "D", "2026-12-16", "12:00", 60, show_as="free"),
                    meeting("e", "E", "2026-12-16")]
    on(hub)
    assert svc.today()["meeting_day"] == {"count": 4, "minutes": 120, "free": {"start": "11:30", "end": "15:00"}}
    clock.advance(hours=7)  # 16:30
    assert svc.today()["meeting_day"]["free"] == {"start": "16:30", "end": "17:00"}


def test_suggests_the_related_task_and_links_as_a_step(svc, hub):
    t = svc.task_create(title="Quarter-end close: Riverside", date="2026-12-31", rule=QUARTERLY, area="work")
    svc.task_create(title="Renew passport", date="2027-02-01")
    on(hub)
    assert svc.today()["meetings"][0]["suggest"] is None  # budget planning isn't related to anything
    m = svc.day("2026-12-17")["meetings"][0]
    assert m["suggest"] == {"id": t["id"], "title": "Quarter-end close: Riverside"}
    m = svc.meeting_link("rev", t["id"])
    assert m["link"]["kind"] == "step" and m["link"]["occ"] == "2026-12-31" and m["suggest"] is None
    steps = svc.task_get(t["id"], "2026-12-31")["steps"]
    assert [(s["text"], s["plan"], s["firm"]) for s in steps] == [("Riverside close review", "2026-12-17", True)]
    assert svc.task_get(t["id"], "2027-03-31")["steps"] == []  # only the quarter the meeting leads up to
    assert svc.meeting_next_get(t["id"])["id"] == "rev"
    svc.meeting_unlink("rev")
    assert svc.task_get(t["id"], "2026-12-31")["steps"] == [] and svc.meeting_next_get(t["id"]) is None


def test_no_suggestion_after_the_deadline_or_when_told_not_related(svc, hub):
    svc.task_create(title="Riverside close", date="2026-12-16", kind="firm")
    on(hub)
    assert svc.day("2026-12-17")["meetings"][0]["suggest"] is None
    svc.task_create(title="Riverside close review pack", date="2026-12-30")
    assert svc.day("2026-12-17")["meetings"][0]["suggest"]
    svc.meeting_nosuggest("rev")
    assert not svc.day("2026-12-17")["meetings"][0]["suggest"] and not svc.day("2026-12-24")["meetings"][0]["suggest"]


def test_as_its_own_task_follows_a_move(svc, hub):
    on(hub)
    link = svc.meeting_task("budget")["link"]
    o = svc.task_get(link["id"])
    assert (o["title"], o["date"], o["time"], o["area"], o["kind"]) == ("Budget planning", "2026-12-16", "11:00", "work", "firm")
    hub.m.events[0].update(date="2026-12-18", end_date="2026-12-18", start="15:00", end="16:00")
    evs = pull(hub)
    o = svc.task_get(link["id"])
    assert (o["date"], o["time"]) == ("2026-12-18", "15:00")
    assert [e["text"] for e in evs if e["type"] == "toast"] == ["“Budget planning” moved to Fri, Dec 18 at 3:00 PM. Updated here too."]
    assert svc.notifications_list()[0]["text"].startswith("“Budget planning” moved")


def test_a_day_changed_by_hand_is_not_undone(svc, hub):
    on(hub)
    i = svc.meeting_task("budget")["link"]["id"]
    svc.task_move(i, to="2026-12-21")
    pull(hub)
    assert svc.task_get(i)["date"] == "2026-12-21"


def test_step_follows_a_move_and_goes_when_canceled(svc, hub):
    t = svc.task_create(title="Riverside close", date="2026-12-31")
    on(hub)
    svc.meeting_link("rev", t["id"])
    hub.m.events[1].update(date="2026-12-18", end_date="2026-12-18")
    pull(hub)
    assert svc.task_get(t["id"])["steps"][0]["plan"] == "2026-12-18"
    del hub.m.events[1]
    evs = pull(hub)
    assert svc.task_get(t["id"])["steps"] == []
    assert any("no longer on your calendar" in e.get("text", "") for e in evs)


def test_done_work_and_tasks_survive_a_cancellation(svc, hub):
    t = svc.task_create(title="Riverside close", date="2026-12-31")
    on(hub)
    st = svc.meeting_link("rev", t["id"])["link"]
    i = svc.meeting_task("budget")["link"]["id"]
    svc.task_step(t["id"], st["step_id"], done=True)
    hub.m.events = hub.m.events[2:]
    pull(hub)
    assert svc.task_get(t["id"])["steps"][0]["done"] and svc.task_get(i)["title"] == "Budget planning"


def test_moved_repeat_with_a_new_id_keeps_its_link(svc, hub):
    t = svc.task_create(title="Riverside close", date="2026-12-31")
    on(hub)
    svc.meeting_link("rev", t["id"])
    hub.m.events[1] = meeting("rev-moved", "Riverside close review", "2026-12-18", "09:00", 60, "close")
    pull(hub)
    steps = svc.task_get(t["id"])["steps"]
    assert len(steps) == 1 and steps[0]["plan"] == "2026-12-18"
    assert svc.meeting_get("rev-moved")["link"]["id"] == t["id"]


def test_always_links_the_coming_repeats_only(svc, hub, clock):
    t = svc.task_create(title="Quarter-end close: Riverside", date="2026-12-31", rule=QUARTERLY)
    on(hub)
    svc.meeting_link("rev", t["id"], always=True)
    assert len(svc.task_get(t["id"], "2026-12-31")["steps"]) == 2  # not January's yet: more than two weeks out
    clock.advance(days=30)
    pull(hub)
    assert [s["text"] for s in svc.task_get(t["id"], "2027-03-31")["steps"]] == ["Riverside close review"]
    svc.task_delete(t["id"])
    hub.m.events.append(meeting("rev4", "Riverside close review", "2027-01-21", "14:00", 60, "close"))
    pull(hub)  # the task is gone: the rule ends quietly
    assert svc.meeting_get("rev4")["link"] is None and svc.meeting_get("rev4")["always"] is None


def test_a_step_deleted_by_hand_is_not_added_again(svc, hub):
    t = svc.task_create(title="Riverside close", date="2026-12-31")
    on(hub)
    st = svc.meeting_link("rev", t["id"], always=True)["link"]
    svc.step_remove(t["id"], st["step_id"])
    pull(hub)
    pull(hub)
    assert [s["plan"] for s in svc.task_get(t["id"])["steps"]] == ["2026-12-24"]
    m = svc.meeting_get("rev")
    assert m["link"] is None and m["suggest"] is None


def test_hidden_meetings_stay_hidden(svc, hub):
    on(hub)
    svc.meeting_hide("rev", always=True)
    hub.m.events.append(meeting("rev5", "Riverside close review", "2026-12-19", "14:00", 60, "close"))
    pull(hub)
    assert all("Riverside close review" not in subjects(d["meetings"]) for d in svc.week()["days"])
    assert svc.meetings_hidden_get() == 1
    svc.meetings_unhide()
    assert subjects(svc.day("2026-12-19")["meetings"]) == ["Riverside close review"]


def test_work_calendar_follows_the_work_personal_switch(svc, hub):
    on(hub)
    assert svc.today(area="work")["meetings"] and not svc.today(area="personal")["meetings"]


def test_plan_my_week_avoids_days_full_of_meetings(svc, hub):
    hub.m.events = [meeting(f"w{n}", "Workshop", "2026-12-17", f"{9 + 2 * n:02d}:00", 120) for n in range(4)]
    on(hub)
    for n in range(2):
        svc.task_create(title=f"Write part {n}", date="2026-12-18", lead_days=7)
    svc.plan_auto()
    assert next(d for d in svc.week()["days"] if d["date"] == "2026-12-17")["work"] == []


def test_switching_off_forgets_meetings_but_keeps_tasks(svc, hub):
    on(hub)
    i = svc.meeting_task("budget")["link"]["id"]
    assert not hub.calendar_off()["cal_on"]
    assert svc.today()["meetings"] == [] and svc.task_get(i)["title"] == "Budget planning"
    assert svc.conn.execute("SELECT COUNT(*) FROM meetings").fetchone()[0] == 0
    assert hub.apply_calendar({"ok": True, "data": hub.m.events}) == []  # a late answer doesn't bring them back


def test_disconnecting_and_another_account_forget_meetings(svc, hub):
    on(hub)
    svc.settings_set("cal_account", "someone@else.test")
    hub.apply_sign_in(run(hub.net_sign_in, None))
    assert svc.conn.execute("SELECT COUNT(*) FROM meetings").fetchone()[0] == 0
    pull(hub)
    hub.net_sign_out()
    hub.apply_sign_out()
    assert svc.conn.execute("SELECT COUNT(*) FROM meetings").fetchone()[0] == 0 and not hub.status()["cal_on"]


def test_permission_taken_away_asks_again_and_keeps_links(svc, hub):
    t = svc.task_create(title="Riverside close", date="2026-12-31")
    on(hub)
    svc.meeting_link("rev", t["id"])
    evs = hub.apply_calendar({"ok": False, "needs_permission": True, "error": m365.CAL_DENIED})
    assert evs[0]["can_cal"] is False and evs[0]["signed_in"] and evs[1]["text"] == m365.CAL_DENIED
    assert hub.calendar_window() is None and len(svc.task_get(t["id"])["steps"]) == 1
    assert hub.apply_calendar({"ok": False, "error": "offline"}, quiet=True) == []


def test_meetings_never_reach_the_phone(svc, hub):
    on(hub)
    assert "Budget planning" not in json.dumps(build_snapshot(svc))
    assert "Calendars.ReadBasic" not in phonehub.PHONE_SCOPES
    svc.meeting_task("budget")
    assert "Budget planning" in json.dumps(build_snapshot(svc))  # the person made it a task


# ------------------------------------------------------------ Microsoft's side
def graph(id="e1", start="2026-12-17T19:00:00.0000000", end="2026-12-17T20:00:00.0000000", **kw):
    return {"id": id, "subject": "Close review", "start": {"dateTime": start, "timeZone": "UTC"},
            "end": {"dateTime": end, "timeZone": "UTC"}, "isAllDay": False, "isCancelled": False, "showAs": "busy",
            "location": {"displayName": "Room 4B"}, "organizer": {"emailAddress": {"name": "Dana", "address": "d@x.test"}},
            "onlineMeeting": {"joinUrl": "https://teams.microsoft.com/l/1"}, "webLink": "https://outlook.office365.com/1",
            "responseStatus": {"response": "accepted"}, **kw}


def test_reads_a_microsoft_event():
    from datetime import datetime, timezone
    m = m365.to_meeting(graph())
    local = datetime(2026, 12, 17, 19, tzinfo=timezone.utc).astimezone()
    assert (m["date"], m["start"], m["minutes"]) == (local.date().isoformat(), local.strftime("%H:%M"), 60)
    assert m["location"] == "Room 4B" and m["online"].startswith("https://teams") and not m["tentative"]
    assert m365.to_meeting(graph(isCancelled=True)) is None
    assert m365.to_meeting(graph(responseStatus={"response": "declined"})) is None
    assert m365.to_meeting(graph(onlineMeeting=None, webLink="javascript:alert(1)"))["web"] is None
    d = m365.to_meeting(graph(start="2026-12-24T00:00:00.0000000", end="2026-12-26T00:00:00.0000000", isAllDay=True))
    assert (d["date"], d["end_date"], d["start"], d["all_day"]) == ("2026-12-24", "2026-12-25", None, True)


class Reply:
    def __init__(self, body, code=200):
        self.body, self.status_code = body, code

    def json(self):
        return self.body


class Session:
    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    def get(self, url, params=None, timeout=None, headers=None):
        self.calls.append((url, params, headers))
        return self.replies.pop(0)


class App:
    def __init__(self):
        self.scopes = []

    def acquire_token_interactive(self, scopes, **kw):
        self.scopes.append(scopes)
        return {"access_token": "t", "id_token_claims": {"preferred_username": "me@corp.test", "tid": "x"}}

    def get_accounts(self):
        return [{"username": "me@corp.test"}]

    def acquire_token_silent(self, scopes, account):
        self.scopes.append(scopes)
        return {"access_token": "t"}


def client(tmp_path, *replies):
    app, ses = App(), Session(*replies)
    c = m365.M365(tmp_path, cid="cid", session=ses, app_factory=lambda: app)
    c.cache_path.write_bytes(b"x")
    return c, app, ses


def test_calendar_permission_is_separate_and_minimal(tmp_path):
    c, app, _ = client(tmp_path)
    assert c.sign_in()["can_cal"] is False and app.scopes[-1] == ["Mail.Read", "User.Read"]
    assert c.sign_in(cal=True)["can_cal"] and app.scopes[-1] == ["Mail.Read", "User.Read", "Calendars.ReadBasic"]


def test_calendar_follows_pages_and_only_talks_to_graph(tmp_path):
    nxt = m365.GRAPH + "/me/calendarView?$skip=1"
    c, app, ses = client(tmp_path, Reply({"value": [graph("a")], "@odata.nextLink": nxt}), Reply({"value": [graph("b")]}))
    c.sign_in(cal=True)
    assert [m["id"] for m in c.calendar("2026-12-01", "2026-12-31")] == ["a", "b"]
    assert app.scopes[-1] == ["Calendars.ReadBasic"] and ses.calls[1][0] == nxt
    assert "body" not in ses.calls[0][1]["$select"] and "ImmutableId" in ses.calls[0][2]["Prefer"]
    c, _, ses = client(tmp_path, Reply({"value": [], "@odata.nextLink": "https://evil.test/x"}))
    c.sign_in(cal=True)
    with pytest.raises(RuntimeError):
        c.calendar("2026-12-01", "2026-12-31")
    assert len(ses.calls) == 1


def test_blocked_by_it_says_so(tmp_path):
    c, _, _ = client(tmp_path, Reply({}, 403))
    c.sign_in(cal=True)
    res = run(c.calendar, "2026-12-01", "2026-12-31")
    assert res["needs_permission"] and "Your IT may need to approve it" in res["error"]
