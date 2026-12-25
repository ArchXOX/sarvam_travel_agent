"""One test for each mistake that people or scores found in v3.0."""
import asyncio
import json
import random
from datetime import date

import httpx
import pytest

from app import checks, costs, ranking
from app.config import Settings
from app.models import Leg, RunStats, Slot
from app.planner import Planner, tidy_name
from app.roads import Roads, estimate
from app.scheduling import build_schedule, is_open
from app.search import Search
from tests.helpers import HINDI, FakeSarvam, FakeSearch, place, trip


def test_hill_roads_use_the_real_driving_time():
    lunch, temple = place("Lunch", lat=30.12, lon=78.32), place("Neelkanth", lat=30.08, lon=78.34)
    roads = Roads([lunch, temple], [[0, 3300], [3300, 0]], [[0, 28000], [28000, 0]])
    assert roads.leg(lunch, temple) == Leg(28, 70)
    assert estimate(lunch, temple).minutes < 30  # what v3.0 believed
    assert roads.leg(lunch, place("Unknown", lat=30.0, lon=78.0)).minutes > 0


def fake_search(tmp_path, answer):
    calls = []

    def handler(request):
        calls.append(request)
        return answer(request)
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return Search(client, Settings(data_dir=str(tmp_path), _env_file=None)), calls


def test_road_table_is_read_once_and_saved(tmp_path):
    a, b = place("A", lat=10, lon=77), place("B", lat=11, lon=78)
    table = {"code": "Ok", "durations": [[0, 600], [660, 0]], "distances": [[0, 9000], [9100, 0]]}
    search, calls = fake_search(tmp_path, lambda r: httpx.Response(200, json=table))
    for _ in range(2):
        roads = asyncio.run(search.roads([a, b, a], RunStats()))
        assert roads.leg(a, b) == Leg(9, 15)
    assert len(calls) == 1 and "77.00000,10.00000;78.00000,11.00000" in str(calls[0].url)


@pytest.mark.parametrize("answer", [lambda r: httpx.Response(503), lambda r: httpx.Response(200, json={"code": "Ok"}),
                                    lambda r: httpx.Response(200, json={"durations": [[0]], "distances": [[0]]})])
def test_plan_still_works_when_the_road_service_fails(tmp_path, answer):
    a, b, stats = place("A", lat=10), place("B", lat=10.1), RunStats()
    search, _ = fake_search(tmp_path, answer)
    assert asyncio.run(search.roads([a, b], stats)).leg(a, b) == estimate(a, b)
    assert stats.errors


def test_total_uses_only_the_recommended_way_to_travel():
    t = trip(language="Gujarati", travellers=2)
    overview = {"getting_there": [{"fare_number": 205}, {"fare_number": 11537}], "recommended_number": 1,
                "room_price": "15,000"}
    days = [{"slots": [{"kind": "lunch", "price": "₹400 થી ₹600"}, {"kind": "visit", "fee": "₹૩૦"},
                       {"kind": "dinner", "price": ""}]}]
    schedule = [[Slot(1, "visit", place("A"), 600, 60, Leg(10, 20))]]
    amounts = [c["amount"] for c in costs.total_costs(t, overview, days, schedule)]
    assert amounts == [410, 15000, 950, 120, 30]


def test_day_trip_has_no_hotel_cost():
    t = trip(end=date(2027, 1, 10))
    items = costs.total_costs(t, {"getting_there": [{"fare": "₹200"}], "room_price": 9000}, [], [[]])
    assert len(items) == 4 and items[0]["amount"] == 400


def test_costs_are_labelled_in_every_language():
    assert set(costs.LABELS) == {*checks.RANGES, "English"}
    assert all(label.count("|") == 4 for label in costs.LABELS.values())
    assert all(checks.in_language(label, name) for name, label in costs.LABELS.items())


def test_one_lake_with_two_names_is_kept_once():
    a, b = place("Fateh Sagar Pal", lat=24.60, lon=73.67), place("FatehSagar Lake Udaipur", lat=24.62, lon=73.68)
    assert len(ranking.sights([a, b], "Udaipur")) == 1
    c, d = place("Ooty Viewpoint", lat=11.40, lon=76.70), place("Ooty View point", lat=11.41, lon=76.71)
    assert len(ranking.sights([c, d], "Ooty")) in (1, 2)  # too generic to be sure from names alone


def test_ganga_aarti_is_only_planned_for_the_evening():
    ghat = place("Rishikesh Ganga Arti Purnanand Ghat")
    assert not is_open(ghat, date(2027, 1, 10), 945, 1005)
    assert is_open(ghat, date(2027, 1, 10), 1050, 1110)
    assert is_open(place("Bharti Bhawan"), date(2027, 1, 10), 945, 1005)


def test_a_normal_city_gets_full_days_near_meals_and_no_long_gaps():
    for seed in range(40):
        r = random.Random(seed)

        def near(name, kind, hours):
            return place(name, kind, lat=10.05 + r.uniform(-.06, .06), lon=77.05 + r.uniform(-.06, .06), hours=hours,
                         rating=round(r.uniform(4, 4.9), 1), reviews=r.randint(100, 9000))
        sights = [near(f"Sight {i}", r.choice(["Museum", "Hindu temple", "Park"]), "9 AM–6 PM") for i in range(35)]
        food = [near(f"Food {i}", "Restaurant", "7 AM–10:30 PM") for i in range(24)]
        days = build_schedule(trip(end=date(2027, 1, 14)), place("Hotel", "Hotel"), food, sights, 500)
        assert all(sum(s.kind == "visit" for s in d) >= 3 for d in days[1:-1])
        for slots in days:
            for a, b in zip(slots, slots[1:]):
                assert b.start - a.end - (b.leg.minutes if b.leg else 0) <= 90
            for s in slots:
                assert not (s.kind == "rest" and s.minutes > 150)
                assert not (s.kind == "lunch" and s.start > 14 * 60 + 30)
                assert not (s.kind in ("breakfast", "lunch", "dinner") and s.leg and s.leg.minutes > 40)


def test_a_close_restaurant_beats_a_slightly_better_one_far_away():
    close = place("Close", "Restaurant", lat=10.06, rating=4.4)
    far = place("Far", "Restaurant", lat=10.35, rating=4.9, reviews=9000)
    days = build_schedule(trip(), place("Hotel", "Hotel"), [far, close], [place("Sight")], 500)
    assert days[0][1].kind == "lunch" and days[0][1].place is close


def test_mixed_scripts_and_incomplete_meals_are_sent_back():
    good = {"name": "जगह", "activity": HINDI, "dish": "इडली", "price": "₹200"}
    assert checks.valid_item(good, "Hindi", "lunch", strict=True)
    assert not checks.valid_item({**good, "dish": ""}, "Hindi", "lunch", strict=True)
    assert checks.valid_item({**good, "dish": ""}, "Hindi", "lunch", strict=False)
    assert not checks.clean_script("ਰਿਸ਼ikesh ਦੇ ਸਥਾਨ", "Punjabi")
    assert not checks.clean_script("દાળ બાટી ચુर्मा", "Gujarati")
    assert checks.clean_script("ਖਾਣਾ ਖਾਓ। (Tulsi Restaurant)", "Punjabi")


def test_a_fare_is_not_mistaken_for_a_train_number():
    ways = {"getting_there": [{"option": "Train 14632", "fare": "11537", "fare_number": 11537}]}
    assert checks.unsupported_train_numbers(ways, "") == ["14632"]


def test_no_flight_on_a_short_trip():
    class Flights(FakeSarvam):
        async def write(self, kind, language, request, facts):
            reply = await super().write(kind, language, request, facts)
            if kind == "overview" and "summary" in reply:
                data = json.loads(reply)
                data["getting_there"].insert(0, {"mode": "फ्लाइट", "option": HINDI, "how": HINDI, "fare_number": 9000})
                data["recommended_number"] = 2
                return json.dumps(data)
            return reply

    class Near(FakeSearch):
        async def locate(self, city, stats):
            return place(city, lat=10.5, lon=77.05)
    plan = asyncio.run(Planner(Near(), Flights(), "s").plan(trip(), RunStats()))
    assert len(plan["o"]["getting_there"]) == 1 and plan["o"]["recommended_number"] == 1
    assert plan["o"]["costs"][0]["amount"] == 1800


def test_repeated_name_in_brackets_is_removed():
    assert tidy_name("Triveni Ghat (Triveni Ghat)") == "Triveni Ghat"
    assert tidy_name("જગદીશ મંદિર (Jagdish Temple)") == "જગદીશ મંદિર (Jagdish Temple)"
