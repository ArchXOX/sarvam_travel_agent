"""Rules every timetable must follow, tried on hundreds of random destinations."""
from datetime import date, timedelta

import pytest

from app.scheduling import build_schedule, first_fit, is_open, open_times
from tests.helpers import place, random_world, trip


def schedules():
    for seed in range(60):
        hotel, food, sights = random_world(seed)
        for days in (1, 2, 3, 7):
            for km in (60, 200, 530, None):
                t = trip(end=date(2027, 1, 10) + timedelta(days=days - 1))
                yield t, hotel, build_schedule(t, hotel, food, sights, km)


@pytest.fixture(scope="module")
def built():
    return list(schedules())


def test_no_overlapping_stops(built):
    for _, _, days in built:
        for slots in days:
            for a, b in zip(slots, slots[1:]):
                travel = b.leg.minutes if b.leg else 0
                assert b.start >= a.end + travel


def test_no_repeated_sights_or_restaurants(built):
    for _, hotel, days in built:
        names = [s.place.title for d in days for s in d if s.place is not hotel]
        assert len(names) == len(set(names))


def test_nothing_is_closed(built):
    for t, hotel, days in built:
        for i, slots in enumerate(days):
            for s in slots:
                if s.place is not hotel:
                    assert is_open(s.place, t.date_of(i), s.start, s.end), (s.kind, s.place.title)


def test_every_day_is_complete(built):
    for t, _, days in built:
        assert len(days) == t.days
        assert days[0][0].kind == "arrive" and days[-1][-1].kind == "depart"
        for slots in days:
            kinds = [s.kind for s in slots]
            assert all(kinds.count(m) <= 1 for m in ("breakfast", "lunch", "dinner"))
            assert slots[-1].end <= 24 * 60


@pytest.mark.parametrize("text,expected", [
    ("9 AM–7:30 PM", [(540, 1170)]),
    ("6 AM–12 PM, 4–8 PM", [(360, 720), (960, 1200)]),
    ("8–11 AM", [(480, 660)]),
    ("6 PM–1 AM", [(1080, 1440)]),
    ("Closed", []), ("Open 24 hours", [(0, 1440)]), ("", [(0, 1440)]),
])
def test_opening_hours(text, expected):
    assert open_times(text) == expected


def test_waits_for_a_temple_to_reopen_after_lunch():
    temple = place("Temple", hours="6 AM–12 PM, 4–8 PM")
    assert first_fit(temple, date(2027, 1, 10), 13 * 60, 60, 1140) == 16 * 60
