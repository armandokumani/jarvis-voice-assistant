from datetime import date, datetime

from jarvis.dates import parse_when, spoken_date, week_end

MON = datetime(2026, 12, 28, 18, 0)  # a Monday


def test_weekday_is_the_coming_one():
    assert parse_when("Friday", MON).date() == date(2027, 1, 1)
    assert parse_when("on friday", MON).date() == date(2027, 1, 1)
    assert parse_when("this friday", MON).date() == date(2027, 1, 1)


def test_same_weekday_means_next_week():
    assert parse_when("monday", MON).date() == date(2027, 1, 4)


def test_next_weekday_skips_a_week():
    assert parse_when("next friday", MON).date() == date(2027, 1, 8)


def test_weekday_with_time():
    d = parse_when("tuesday at 3pm", MON)
    assert (d.date(), d.hour, d.minute) == (date(2026, 12, 29), 15, 0)


def test_relative_times():
    assert parse_when("in 20 minutes", MON) == datetime(2026, 12, 28, 18, 20)
    assert parse_when("tomorrow", MON).date() == date(2026, 12, 29)


def test_month_day_prefers_future():
    assert parse_when("January 15", MON).date() == date(2027, 1, 15)


def test_week_end_is_sunday():
    assert week_end(date(2026, 12, 28)) == date(2027, 1, 3)


def test_spoken_date():
    today = date(2026, 12, 28)
    assert spoken_date(today, today) == "today"
    assert spoken_date(date(2026, 12, 29), today) == "tomorrow"
    assert spoken_date(date(2027, 1, 1), today) == "Friday"
