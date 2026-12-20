from datetime import date

import pytest

from todoit.core.recurrence import describe, is_occurrence, next_occurrence, normalize, occurrences


def R(freq, interval=1, byweekday=None, bymonthday=None, until=None):
    return {"freq": freq, "interval": interval, "byweekday": byweekday or [],
            "bymonthday": bymonthday or [], "until": until}


def D(s):
    return date.fromisoformat(s)


def test_daily():
    assert occurrences(R("daily"), D("2026-12-30"), D("2026-12-01"), D("2027-01-02")) == [
        D("2026-12-30"), D("2026-12-31"), D("2027-01-01"), D("2027-01-02")]


def test_daily_interval_aligns_to_anchor():
    got = occurrences(R("daily", 3), D("2026-12-01"), D("2026-12-05"), D("2026-12-12"))
    assert got == [D("2026-12-07"), D("2026-12-10")]


def test_never_before_anchor():
    assert occurrences(R("daily"), D("2026-12-16"), D("2026-12-01"), D("2026-12-15")) == []


def test_weekly_default_weekday_from_anchor():
    got = occurrences(R("weekly"), D("2026-12-16"), D("2026-12-01"), D("2027-01-06"))
    assert got == [D("2026-12-16"), D("2026-12-23"), D("2026-12-30"), D("2027-01-06")]


def test_weekly_multiple_days_interval_2():
    rule = R("weekly", 2, [0, 3])
    got = occurrences(rule, D("2026-12-14"), D("2026-12-14"), D("2027-01-10"))
    assert got == [D("2026-12-14"), D("2026-12-17"), D("2026-12-28"), D("2026-12-31")]


def test_weekly_starting_midweek_skips_earlier_days_of_anchor_week():
    got = occurrences(R("weekly", 1, [0, 4]), D("2026-12-16"), D("2026-12-14"), D("2026-12-21"))
    assert got == [D("2026-12-18"), D("2026-12-21")]


def test_weekdays():
    got = occurrences(R("weekly", 1, [0, 1, 2, 3, 4]), D("2026-12-18"), D("2026-12-18"), D("2026-12-22"))
    assert got == [D("2026-12-18"), D("2026-12-21"), D("2026-12-22")]


def test_monthly_31_lands_on_last_day_of_short_months():
    got = occurrences(R("monthly", 1, bymonthday=[31]), D("2026-01-31"), D("2026-01-01"), D("2026-06-30"))
    assert got == [D("2026-01-31"), D("2026-02-28"), D("2026-03-31"), D("2026-04-30"),
                   D("2026-05-31"), D("2026-06-30")]


def test_monthly_31_in_leap_february():
    got = occurrences(R("monthly", 1, bymonthday=[31]), D("2028-01-31"), D("2028-02-01"), D("2028-02-29"))
    assert got == [D("2028-02-29")]


def test_monthly_30_and_31_do_not_duplicate_in_february():
    got = occurrences(R("monthly", 1, bymonthday=[30, 31]), D("2026-01-30"), D("2026-02-01"), D("2026-02-28"))
    assert got == [D("2026-02-28")]


def test_monthly_last_day():
    got = occurrences(R("monthly", 1, bymonthday=[-1]), D("2026-01-01"), D("2026-01-01"), D("2026-03-31"))
    assert got == [D("2026-01-31"), D("2026-02-28"), D("2026-03-31")]


def test_monthly_default_day_and_interval():
    got = occurrences(R("monthly", 2), D("2026-01-15"), D("2026-01-01"), D("2026-07-31"))
    assert got == [D("2026-01-15"), D("2026-03-15"), D("2026-05-15"), D("2026-07-15")]


def test_yearly_leap_day():
    got = occurrences(R("yearly"), D("2028-02-29"), D("2028-01-01"), D("2033-12-31"))
    assert got == [D("2028-02-29"), D("2029-02-28"), D("2030-02-28"), D("2031-02-28"),
                   D("2032-02-29"), D("2033-02-28")]


def test_until_is_inclusive():
    rule = R("daily", until="2026-12-18")
    assert occurrences(rule, D("2026-12-16"), D("2026-12-01"), D("2026-12-31")) == [
        D("2026-12-16"), D("2026-12-17"), D("2026-12-18")]


def test_until_before_range():
    assert occurrences(R("weekly", until="2026-12-01"), D("2026-11-01"), D("2026-12-10"), D("2026-12-31")) == []


def test_next_and_is_occurrence():
    rule = R("monthly", 1, bymonthday=[1])
    assert next_occurrence(rule, D("2026-01-01"), D("2026-12-16")) == D("2027-01-01")
    assert is_occurrence(rule, D("2026-01-01"), D("2026-12-01"))
    assert not is_occurrence(rule, D("2026-01-01"), D("2026-12-02"))
    assert next_occurrence(R("daily", until="2026-01-05"), D("2026-01-01"), D("2026-02-01")) is None


def test_string_rule_and_dates_accepted():
    assert occurrences('{"freq":"daily"}', "2026-12-16", "2026-12-16", "2026-12-17") == [
        D("2026-12-16"), D("2026-12-17")]


def test_normalize_validates():
    with pytest.raises(ValueError):
        normalize({"freq": "hourly"})
    with pytest.raises(ValueError):
        normalize({"freq": "weekly", "byweekday": [7]})
    assert normalize({"freq": "weekly"}, "2026-12-16")["byweekday"] == [2]


@pytest.mark.parametrize("rule,text", [
    (R("weekly", 1, [2]), "Every Wednesday"),
    (R("daily"), "Every day"),
    (R("daily", 3), "Every 3 days"),
    (R("monthly", 1, bymonthday=[1]), "Monthly on the 1st"),
    (R("monthly", 1, bymonthday=[1, 15]), "Monthly on the 1st and 15th"),
    (R("monthly", 1, bymonthday=[-1]), "Monthly on the last day"),
    (R("monthly", 1, bymonthday=[22]), "Monthly on the 22nd"),
    (R("monthly", 1, bymonthday=[13]), "Monthly on the 13th"),
    (R("weekly", 2, [0, 3]), "Every 2 weeks on Mon, Thu"),
    (R("weekly", 1, [0, 3]), "Every Mon, Thu"),
    (R("weekly", 1, [0, 1, 2, 3, 4]), "Every weekday"),
    (R("weekly", 1, [5, 6]), "Every weekend"),
    (R("weekly"), "Every week"),
    (R("yearly"), "Every year"),
    (R("daily", until="2027-01-05"), "Every day until Jan 5"),
])
def test_describe(rule, text):
    assert describe(rule) == text


def test_describe_none():
    assert describe(None) is None
