"""Reminders Windows shows while ToDo It is closed: what is planned, and keeping Windows in step."""
from datetime import datetime
from xml.etree import ElementTree

import pytest

from todoit import winremind
from todoit.core import seed, upcoming

NOW = datetime(2026, 12, 16, 9, 30)  # Wednesday


def P(svc, now=NOW, **kw):
    return [(n["at"].strftime("%m-%d %H:%M"), n["title"], n["body"]) for n in upcoming.plan(svc, now, **kw)]


@pytest.fixture(autouse=True)
def at_now(clock):
    clock.set(NOW)


def test_timed_reminder_at_its_time_only_when_asked(svc):
    svc.task_create(title="Call Sam", date="2026-12-16", time="15:00", remind=True)
    svc.task_create(title="Quiet one", date="2026-12-16", time="16:00")
    assert P(svc) == [("12-16 15:00", "Call Sam", "Now · 3:00 PM")]


def test_passed_done_and_deleted_are_not_planned(svc):
    svc.task_create(title="Earlier", date="2026-12-16", time="08:00", remind=True)
    a = svc.task_create(title="Done", date="2026-12-16", time="15:00", remind=True)
    b = svc.task_create(title="Gone", date="2026-12-16", time="15:00", remind=True)
    svc.task_complete(id=a["id"], done=True)
    svc.task_delete(id=b["id"])
    assert P(svc) == []


def test_morning_note_day_before_and_day_of(svc):
    svc.task_create(title="Renew passport", date="2026-12-18")
    assert P(svc) == [("12-17 09:00", "Due tomorrow: Renew passport", ""), ("12-18 09:00", "Due today: Renew passport", "")]


def test_several_things_make_one_note(svc):
    for t in "ABCDE":
        svc.task_create(title=t, date="2026-12-18")
    got = P(svc)
    assert [g[0] for g in got] == ["12-17 09:00", "12-18 09:00"]
    assert got[1][1:] == ("5 things on your list", "Due today: A\nDue today: B\nDue today: C\nand 2 more")


def test_own_reminders_replace_the_usual_ones(svc):
    svc.task_create(title="Filing", date="2026-12-22", reminders=[3])
    assert P(svc) == [("12-19 09:00", "Due in 3 days: Filing", "")]


def test_reminder_far_ahead_of_the_due_date(svc):
    svc.task_create(title="Lease", date="2027-01-20", reminders=[30])
    assert P(svc) == [("12-21 09:00", "Due in 30 days: Lease", "")]


def test_late_only_for_things_that_stay(svc):
    svc.task_create(title="Errand", date="2026-12-17")
    svc.task_create(title="Tax", date="2026-12-17", kind="firm")
    texts = [g[1] + g[2] for g in P(svc) if g[0] == "12-18 09:00"]
    assert texts == ["Past due: Tax"]


def test_daily_repeats_and_examples_stay_out_of_the_morning_note(svc):
    seed.seed(svc)
    svc.task_create(title="Stretch", date="2026-12-16", rule={"freq": "daily", "interval": 1})
    assert P(svc) == []


def test_todays_note_only_if_not_looked_at_today(svc):
    svc.task_create(title="Rent", date="2026-12-16")
    early = datetime(2026, 12, 16, 7, 0)
    assert P(svc, early, seen_today=True) == []
    assert P(svc, early, seen_today=False) == [("12-16 09:00", "Due today: Rent", "")]


def test_switches(svc):
    svc.task_create(title="Rent", date="2026-12-18")
    svc.settings_set(key="notify_due", value=False)
    assert P(svc) == []
    svc.settings_set(key="notify_due", value=True)
    svc.settings_set(key="notify_windows", value=False)
    assert P(svc) == []


def test_two_weeks_at_most(svc):
    svc.task_create(title="Weekly", date="2026-12-16", rule={"freq": "weekly", "interval": 1}, lead_days=0)
    assert max(g[0] for g in P(svc)) <= "12-29 09:00"


def test_links_round_trip_and_others_are_refused():
    assert winremind.from_link(winremind.link("a b&c", "2026-12-18")) == {"id": "a b&c", "occ": "2026-12-18"}
    assert winremind.from_link(winremind.link(None)) == {"id": None, "occ": None}
    for x in ("", "show", "https://example.com/?id=1", "--flag"):
        assert winremind.from_link(x) is None


def test_toast_text_is_escaped():
    n = {"title": 'A & B <"x">\x07', "body": "one\ntwo", "id": "i&1", "occ": None}
    root = ElementTree.fromstring(winremind.toast_xml(n))
    assert [t.text for t in root.iter("text")] == ['A & B <"x">', "one\ntwo"]
    assert winremind.from_link(root.get("launch"))["id"] == "i&1"


class FakeToasts:
    def __init__(self):
        self.held, self.calls = {}, 0

    def blocked(self):
        return False

    def scheduled(self):
        return dict(self.held)

    def add(self, k, n):
        assert len(k) <= 16 and k not in self.held
        self.held[k] = k
        self.calls += 1

    def remove(self, t):
        del self.held[t]
        self.calls += 1


def test_windows_follows_the_plan(svc):
    f = FakeToasts()
    r = winremind.Reminders(svc, f)
    t = svc.task_create(title="Call", date="2026-12-17", time="15:00", remind=True)
    r.sync(False, NOW)
    assert len(f.held) == 1
    n = f.calls
    r.sync(False, NOW)
    assert f.calls == n  # nothing changed: Windows is left alone
    before = set(f.held)
    svc.task_update(id=t["id"], fields={"time": "16:00"})
    r.sync(False, NOW)
    assert len(f.held) == 1 and set(f.held) != before
    svc.task_complete(id=t["id"], done=True)
    r.sync(False, NOW)
    assert not f.held


def test_a_reminder_being_shown_is_left_alone(svc):
    class Toast:
        delivery_time = NOW.astimezone()
    f = FakeToasts()
    f.held["old"] = Toast()
    f.remove = lambda t: pytest.fail("removed a reminder that was about to show")
    winremind.Reminders(svc, f).sync(False, NOW.replace(second=5))


def test_not_shown_twice_while_in_the_app(svc):
    f = FakeToasts()
    r = winremind.Reminders(svc, f)
    svc.task_create(title="Call", date="2026-12-16", time="09:31", remind=True)
    r.sync(False, NOW)
    assert len(f.held) == 1
    r.sync(True, NOW)
    assert not f.held


def test_without_windows_it_does_nothing(svc):
    r = winremind.Reminders(svc)
    assert r.status() == {"available": False, "blocked": False}
    r.sync(True, NOW)
