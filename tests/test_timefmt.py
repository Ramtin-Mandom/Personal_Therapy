from datetime import date, datetime

import pytest

from app.timefmt import day_label, entry_line, part_of_day, session_title


@pytest.mark.parametrize("hour,expected", [
    (5, "morning"), (11, "morning"), (12, "afternoon"), (16, "afternoon"),
    (17, "evening"), (21, "evening"), (22, "night"), (0, "night"), (4, "night"),
])
def test_part_of_day(hour, expected):
    assert part_of_day(hour) == expected


def test_part_of_day_rejects_bad_hour():
    with pytest.raises(ValueError):
        part_of_day(24)
    with pytest.raises(ValueError):
        part_of_day(-1)


def test_session_title_basic():
    # 2026-12-07 is a Monday
    assert session_title(datetime(2026, 12, 7, 19, 30), []) == "Monday evening"


def test_session_title_collision_adds_date():
    existing = ["Monday evening"]
    assert session_title(datetime(2026, 12, 7, 19, 30), existing) == "Monday evening · 7 Dec"


def test_session_title_second_collision_adds_ordinal():
    existing = ["Monday evening", "Monday evening · 7 Dec"]
    assert session_title(datetime(2026, 12, 7, 20, 0), existing) == "Monday evening · 7 Dec (2)"
    existing.append("Monday evening · 7 Dec (2)")
    assert session_title(datetime(2026, 12, 7, 20, 0), existing) == "Monday evening · 7 Dec (3)"


def test_session_title_other_days():
    assert session_title(datetime(2026, 12, 6, 9, 0), set()) == "Sunday morning"
    assert session_title(datetime(2026, 12, 4, 23, 15), ("Monday evening",)) == "Friday night"


@pytest.mark.parametrize("entry,expected", [
    (date(2026, 12, 7), "Today"),
    (date(2026, 12, 6), "Yesterday"),
    (date(2026, 12, 2), "Wednesday"),
    (date(2026, 12, 1), "Tuesday"),
    (date(2026, 11, 30), "30 Nov"),
    (date(2025, 12, 31), "31 Dec 2025"),
    (date(2026, 12, 9), "9 Dec"),
])
def test_day_label(entry, expected):
    assert day_label(entry, today=date(2026, 12, 7)) == expected


def test_entry_line():
    assert entry_line(date(2026, 12, 1), "Opened one practice question", today=date(2026, 12, 7)) \
        == "Tuesday · Opened one practice question"


def test_entry_line_strips_note():
    assert entry_line(date(2026, 12, 7), "  Did it \n", today=date(2026, 12, 7)) == "Today · Did it"
