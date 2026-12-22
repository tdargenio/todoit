from datetime import datetime

import pytest

from todoit.core.nlp import parse

NOW = datetime(2026, 12, 16, 9, 30)  # Wednesday


def P(text, now=NOW):
    return parse(text, now)


def test_tomorrow_time_people():
    p = P("call mom tomorrow 6pm")
    assert p["title"] == "Call mom"
    assert p["date"] == "2026-12-17"
    assert p["time"] == "18:00"
    assert p["category"] == "People"
    assert p["rule"] is None
    kinds = {c["kind"]: c for c in p["chips"]}
    assert kinds["date"] == {"icon": "ti-calendar", "label": "Tomorrow · Thu, Dec 17", "kind": "date"}
    assert kinds["time"] == {"icon": "ti-clock", "label": "6:00 PM", "kind": "time"}
    assert kinds["category"] == {"icon": "ti-tag", "label": "People", "kind": "category"}


@pytest.mark.parametrize("text,date", [
    ("dentist today", "2026-12-16"),
    ("walk friday", "2026-12-18"),
    ("walk on friday", "2026-12-18"),
    ("review wednesday", "2026-12-16"),
    ("review next wednesday", "2026-12-23"),
    ("review next tuesday", "2026-12-22"),
    ("stuff on sat", "2026-12-19"),
    ("thing in 3 days", "2026-12-19"),
    ("thing in two weeks", "2026-12-30"),
    ("thing in a month", "2027-01-16"),
    ("wrap gifts dec 24", "2026-12-24"),
    ("wrap gifts december 24th", "2026-12-24"),
    ("wrap gifts 24 dec", "2026-12-24"),
    ("wrap gifts 12/24", "2026-12-24"),
    ("plan 1/5", "2027-01-05"),           # passed this year -> next year
    ("party jan 3", "2027-01-03"),
    ("party 2027-03-01", "2027-03-01"),
    ("thing day after tomorrow", "2026-12-18"),
    ("thing next week", "2026-12-21"),
])
def test_dates(text, date):
    assert P(text)["date"] == date


@pytest.mark.parametrize("text,time", [
    ("x 9am", "09:00"),
    ("x 9:30 pm", "21:30"),
    ("x at 14:00", "14:00"),
    ("x noon", "12:00"),
    ("x at noon", "12:00"),
    ("x 12am", "00:00"),
    ("x 12pm", "12:00"),
    ("x at 5", "17:00"),
    ("x at 9", "09:00"),
    ("x 7 p.m.", "19:00"),
])
def test_times(text, time):
    assert P(text)["time"] == time
    assert P(text)["title"] == "X"


def test_tonight():
    p = P("finish slides tonight")
    assert p["date"] == "2026-12-16" and p["time"] == "20:00" and p["title"] == "Finish slides"


def test_tonight_with_time():
    assert P("call sam tonight at 9pm")["time"] == "21:00"


@pytest.mark.parametrize("text,freq,interval,byweekday,bymonthday,title", [
    ("stretch every day", "daily", 1, [], [], "Stretch"),
    ("stretch daily", "daily", 1, [], [], "Stretch"),
    ("standup every weekday", "weekly", 1, [0, 1, 2, 3, 4], [], "Standup"),
    ("review budget every week", "weekly", 1, [2], [], "Review budget"),
    ("review budget weekly", "weekly", 1, [2], [], "Review budget"),
    ("gym every monday", "weekly", 1, [0], [], "Gym"),
    ("gym every mon and thu", "weekly", 1, [0, 3], [], "Gym"),
    ("gym every monday, wednesday and friday", "weekly", 1, [0, 2, 4], [], "Gym"),
    ("gym on mondays and thursdays", "weekly", 1, [0, 3], [], "Gym"),
    ("sync every 2 weeks", "weekly", 2, [2], [], "Sync"),
    ("sync every 2 weeks on mon, thu", "weekly", 2, [0, 3], [], "Sync"),
    ("sync every other week", "weekly", 2, [2], [], "Sync"),
    ("pay rent every month", "monthly", 1, [], [16], "Pay rent"),
    ("pay rent monthly", "monthly", 1, [], [16], "Pay rent"),
    ("pay rent every 1st", "monthly", 1, [], [1], "Pay rent"),
    ("pay rent every 15th", "monthly", 1, [], [15], "Pay rent"),
    ("pay rent every 1st and 15th", "monthly", 1, [], [1, 15], "Pay rent"),
    ("pay rent on the 1st of every month", "monthly", 1, [], [1], "Pay rent"),
    ("renew domain every year", "yearly", 1, [], [], "Renew domain"),
    ("water plants every 3 days", "daily", 3, [], [], "Water plants"),
])
def test_recurrence(text, freq, interval, byweekday, bymonthday, title):
    p = P(text)
    r = p["rule"]
    assert r["freq"] == freq and r["interval"] == interval
    assert r["byweekday"] == byweekday and r["bymonthday"] == bymonthday
    assert r["until"] is None
    assert p["title"] == title
    assert p["chips"][0]["kind"] == "repeat" and p["chips"][0]["icon"] == "ti-repeat"
    assert p["date"] is not None  # first occurrence on/after today


def test_recurrence_date_is_first_occurrence():
    assert P("pay rent every 1st")["date"] == "2027-01-01"
    assert P("gym every monday")["date"] == "2026-12-21"
    assert P("standup every weekday")["date"] == "2026-12-16"
    assert P("pay rent every 1st")["chips"][0]["label"] == "Monthly on the 1st"
    assert P("gym every monday")["chips"][0]["label"] == "Every Monday"


def test_every_weekday_name_does_not_become_a_date_chip():
    kinds = [c["kind"] for c in P("gym every monday 7am")["chips"]]
    assert "date" not in kinds and kinds[0] == "repeat" and "time" in kinds


@pytest.mark.parametrize("text,cat", [
    ("pay electricity bill", "Money"),
    ("call grandma", "People"),
    ("dentist appointment", "Health"),
    ("buy milk", "Errand"),
    ("do laundry", "Home"),
    ("draft the proposal", "Focus"),
    ("xyzzy plugh", "Focus"),  # nothing known -> Focus
    ("meditate", "Health"),
    ("something #home", "Home"),
])
def test_categories(text, cat):
    assert P(text)["category"] == cat


def test_learned_fallback_category():
    # "vitamins" isn't a keyword but is in the learner's seed vocabulary.
    assert P("order more vitamin d")["category"] in ("Health", "Errand")
    assert P("sort out the lawn")["category"] == "Home"


@pytest.mark.parametrize("text", ["pay rent!", "urgent: pay rent", "pay rent asap", "!! pay rent"])
def test_priority_and_remind(text):
    p = P(text)
    assert p["priority"] == 1 and p["remind"] is True
    assert p["title"] == "Pay rent"
    assert {"icon": "ti-bell", "label": "Reminder on", "kind": "remind"} in p["chips"]


def test_remind_me():
    p = P("remind me to call the bank friday")
    assert p["remind"] is True and p["priority"] == 0
    assert p["title"] == "Call the bank" and p["date"] == "2026-12-18"


def test_title_is_stripped_and_capitalized():
    assert P("pick up dry cleaning at 5pm on friday")["title"] == "Pick up dry cleaning"
    assert P("  submit   report   tomorrow  ")["title"] == "Submit report"


def test_empty_text():
    p = P("")
    assert p["title"] == "" and p["chips"] == [] and p["date"] is None


def test_parse_shape():
    p = P("call mom tomorrow 6pm")
    assert set(p) >= {"title", "date", "time", "rule", "category", "remind", "chips"}
    for c in p["chips"]:
        assert set(c) == {"icon", "label", "kind"}
        assert c["kind"] in {"repeat", "date", "time", "category", "remind"}


def test_invalid_date_is_left_in_title():
    p = P("note 2/30 stuff")
    assert p["date"] is None


@pytest.mark.parametrize("text,interval,byweekday,title", [
    ("Payroll every other Thursday", 2, [3], "Payroll"),
    ("Payroll biweekly on Friday", 2, [4], "Payroll"),
    ("Payroll fortnightly", 2, None, "Payroll"),
])
def test_every_other_weekday(text, interval, byweekday, title):
    p = P(text)
    assert p["rule"]["freq"] == "weekly" and p["rule"]["interval"] == interval
    if byweekday is not None:
        assert p["rule"]["byweekday"] == byweekday
    assert p["title"] == title


def test_quarterly_said_twice():
    p = P("Quarterly taxes every 3 months on the 15th")
    assert p["rule"]["freq"] == "monthly" and p["rule"]["interval"] == 3 and p["rule"]["bymonthday"] == [15]
    assert p["title"] == "Taxes"
