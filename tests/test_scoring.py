"""Each score is tested on a mistake found while reading real v3.0 plans."""
import pytest

from app import scoring
from scripts.record import load_cases


def make(slots, costs=(), n=1, language="English", **more):
    return {"q": {"lang": language, "n": n, "city": "Mumbai", "state": "Maharashtra", "dest": "Goa"},
            "o": {"costs": [{"item": i, "amount": a} for i, a in costs], **more.pop("o", {})},
            "days": [{"title": "", "slots": slots}], **more}


def slot(kind="visit", start=600, dur=60, minutes=10, en="Fort", **more):
    return {"kind": kind, "start": start, "dur": dur, "leg": {"km": 1, "min": minutes}, "en": en, "open": True,
            "written": True, "activity": "A lovely old fort", **more}


def test_same_sight_with_different_spelling():
    assert scoring.repeated_sights(["Ooty Viewpoint", "Ooty View point", "Ooty Lake View point"]) == 1
    assert scoring.repeated_sights(["Agra Fort", "Taj Mahal"]) == 0


@pytest.mark.parametrize("costs,n,expected", [
    ([("flight", 6000), ("train", 500), ("stay", 1), ("food", 1), ("local", 1)], 4, 1),
    ([("फ्लाइट", 6000), ("ट्रेन", 500)], 4, 1),
    ([("سفر", 600), ("stay", "₹15,000"), ("a", 1), ("b", 1), ("c", 1)], 1, 1),
    ([("travel", 600), ("stay", 0), ("a", 1), ("b", 1), ("c", 1)], 1, 0),
    ([("travel", 600), ("stay", 4000)], 3, 0),
])
def test_cost_mistakes(costs, n, expected):
    assert scoring.cost_problems(make([slot()], costs, n)) == expected


def test_far_meals_gaps_and_overlaps():
    s = scoring.score_plan(make([slot("breakfast", 480, minutes=110), slot(start=800), slot(start=865, en="B")]))
    rest = scoring.score_plan(make([slot("rest", 600, 200)]))
    assert rest["idle_gaps"] == 1
    assert (s["far_meals"], s["idle_gaps"], s["overlaps"]) == (1, 1, 1)


def test_flight_on_a_short_trip():
    o = {"getting_there": [{"mode": "ଫ୍ଲାଇଟ୍"}, {"mode": "train"}]}
    assert scoring.score_plan(make([slot()], o=o, road_km=60))["odd_flights"] == 1
    assert scoring.score_plan(make([slot()], o=o, road_km=500))["odd_flights"] == 0


def test_names_that_were_not_in_the_search_results():
    plan = make([slot(activity="See it (Imaginary Palace) then eat (Veg) at (Royal Cafe)")])
    assert scoring.unsupported_names(plan, "The Royal Cafe is popular") == ["Imaginary Palace"]


def test_there_are_30_valid_trips_in_all_14_languages():
    cases = load_cases()
    assert len({name for name, _ in cases}) == 30
    assert len({trip.language for _, trip in cases}) == 14
    assert {trip.days for _, trip in cases} == set(range(1, 8))
