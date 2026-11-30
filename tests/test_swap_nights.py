from datetime import datetime

import pytest

from tradeverdict import swap_nights
from tradeverdict.spec import mt5_day_to_python


def dt(day, hour=10):
    # November 2026: the 2nd is a Monday
    return datetime(2026, 11, day, hour)


def test_same_day_is_free():
    assert swap_nights(dt(4, 9), dt(4, 22)) == 0


def test_one_ordinary_night():
    assert swap_nights(dt(2), dt(3)) == 1  # Monday to Tuesday


def test_wednesday_night_is_triple():
    assert swap_nights(dt(4), dt(5)) == 3  # Wednesday to Thursday


def test_weekend_nights_are_free():
    # Friday to Monday: only Friday night counts
    assert swap_nights(dt(6), dt(9)) == 1


def test_full_week():
    # Monday to Friday: Mon 1 + Tue 1 + Wed 3 + Thu 1
    assert swap_nights(dt(2), dt(6)) == 6


def test_two_weeks_monday_to_monday():
    # (1 + 1 + 3 + 1 + 1) per week
    assert swap_nights(dt(2), dt(16)) == 14


def test_other_triple_day():
    # Some brokers charge the triple on Friday (MT5 day 5)
    assert swap_nights(dt(4), dt(5), triple_day_mt5=5) == 1
    assert swap_nights(dt(6), dt(9), triple_day_mt5=5) == 3


def test_closing_just_after_midnight_counts():
    assert swap_nights(datetime(2026, 11, 2, 23, 59), datetime(2026, 11, 3, 0, 1)) == 1


@pytest.mark.parametrize("mt5,py", [(0, 6), (1, 0), (3, 2), (6, 5)])
def test_day_numbering(mt5, py):
    assert mt5_day_to_python(mt5) == py
