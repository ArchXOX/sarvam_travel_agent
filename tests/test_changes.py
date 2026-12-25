"""Mid-plan changes: every changed plan must still obey the rules of a new one."""
import asyncio
import json
from datetime import date

import pytest

from app import scheduling, tickets
from app.changes import MEALS, Change, Editor, Look
from app.models import PlanError, RunStats
from app.planner import Planner
from app.roads import Roads
from tests.helpers import HINDI, FakeSarvam, FakeSearch, place, random_world, trip
from tests.test_api import BODY, client  # noqa: F401


class World(FakeSearch):
    """A different made-up town for each seed, with three hotels."""

    def __init__(self, seed=3, found=()):
        self.seed, self.found = seed, list(found)

    async def places(self, trip, stats):
        _, food, sights = random_world(self.seed)
        hotels = [place(f"Hotel {n}", "Hotel", lat=10.05 + n / 50, rating=4.8 - n / 10, reviews=5000) for n in range(3)]
        return [hotels, [], food, [], sights, []]

    async def find(self, name, destination, stats):
        return self.found


class Writer(FakeSarvam):
    """Always replies well, and gives each reply a number so tests can see what was rewritten."""
    replies = 0

    async def write(self, kind, language, request, facts):
        self.calls.append((kind, request))
        self.replies += 1
        if kind == "refresh":
            return json.dumps({"summary": HINDI + " नया", "why_visit": HINDI})
        if kind == "overview":
            return json.dumps({"title": HINDI, "summary": HINDI, "getting_there": [{"mode": "ट्रेन", "how": HINDI,
                               "fare_number": 900}], "recommended_number": 1,
                               "room_price": 5000, "hotel_reason": HINDI})
        ids = [int(x.split(" |")[0]) for x in ("\n" + facts.split("SCHEDULE")[1]).split("\nid ")[1:]]
        if "Now return items only" in request:
            ids = [int(n) for n in request.split("slot ids ")[-1].rstrip(".").split(",")]
        items = [{"id": i, "name": "जगह", "activity": HINDI, "tip": f"{HINDI} {self.replies}", "dish": "इडली",
                  "price": "₹200", "fee": "₹50"} for i in ids]
        return json.dumps({"title": HINDI, "items": items, "day_cost": "₹900", "evening_note": HINDI})


def start(seed=3, found=(), **changes):
    planner = Planner(World(seed, found), Writer(), "s")
    plan = asyncio.run(planner.plan(trip(**changes), RunStats()))
    planner.sarvam.calls.clear()
    return Editor(planner), plan


def do(editor, plan, action, **more):
    return asyncio.run(editor.apply(Change(ticket=plan["ticket"], action=action, **more), RunStats()))


def look(editor, plan, day, stop):
    return asyncio.run(editor.options(Look(ticket=plan["ticket"], day=day, stop=stop), RunStats()))


def stops(plan, day, kind="visit"):
    return [(n, s["en"]) for n, s in enumerate(plan["days"][day]["slots"], 1) if s["kind"] == kind]


def check(plan):
    """The rules: in order, enough travel time, open, one lunch, nothing repeated, everything written."""
    visited, eaten = [], []
    for n, day in enumerate(plan["days"]):
        slots = day["slots"]
        for a, b in zip(slots, slots[1:]):
            assert b["start"] >= a["start"] + a["dur"] + (b["leg"]["min"] if b["leg"] else 0)
        assert all(s["open"] is not False for s in slots if s["kind"] == "visit")
        kinds = [s["kind"] for s in slots]
        assert kinds.count("lunch") <= 1
        assert kinds[-1] == ("depart" if n == len(plan["days"]) - 1 else "dinner")
        assert kinds[0] == ("arrive" if n == 0 else "breakfast")
        assert all(s["written"] for s in slots)
        visited += [s["en"] for s in slots if s["kind"] == "visit"]
        eaten += [s["en"] for s in slots if s["kind"] in MEALS and not s["en"].startswith("Hotel")]
    assert len(visited) == len(set(visited)) and len(eaten) == len(set(eaten))


@pytest.mark.parametrize("seed", range(12))
def test_every_kind_of_change_keeps_the_rules(seed):
    editor, plan = start(seed)
    done = 0
    for day in range(3):
        for kind in ("visit", *MEALS):
            for stop, name in stops(plan, day, kind)[:2]:
                for option in look(editor, plan, day, stop)[:2]:
                    new = do(editor, plan, "place", day=day, stop=stop, title=option["title"])
                    check(new)
                    names = [s["en"] for s in new["days"][day]["slots"]]
                    assert option["title"] in names
                    if kind == "visit":
                        assert name not in names
                    assert [d for i, d in enumerate(new["days"]) if i != day] == \
                           [d for i, d in enumerate(plan["days"]) if i != day]
                    done += 1
        for action in ("remove", "day", "rainy"):
            try:
                new = do(editor, plan, action, day=day, stop=(stops(plan, day) or [(1, "")])[0][0])
            except PlanError:
                continue
            check(new)
            done += 1
    try:
        check(do(editor, plan, "hotel", title="Hotel 1"))
        done += 1
    except PlanError:
        pass
    assert done > 3


def test_only_the_changed_stops_are_written_again():
    editor, plan = start()
    day = next(i for i in range(3) if len(stops(plan, i)) > 1)
    stop, name = stops(plan, day)[-1]
    option = look(editor, plan, day, stop)[0]
    new = do(editor, plan, "place", day=day, stop=stop, title=option["title"])
    old = {s["en"]: s["tip"] for s in plan["days"][day]["slots"]}
    assert [k for k, _ in editor.sarvam.calls].count("day") == 1
    assert "Now return items only" in next(r for k, r in editor.sarvam.calls if k == "day")
    first = plan["days"][day]["slots"][0]
    assert new["days"][day]["slots"][0]["tip"] == old[first["en"]]
    assert new["o"]["summary"].endswith("नया") and new["o"]["getting_there"] == plan["o"]["getting_there"]


def test_changes_can_follow_each_other_and_a_replaced_place_is_free_again():
    editor, plan = start()
    day = next(i for i in range(3) if stops(plan, i))
    stop, name = stops(plan, day)[0]
    new = do(editor, plan, "place", day=day, stop=stop, title=look(editor, plan, day, stop)[0]["title"])
    place_now = next(n for n, t in stops(new, day) if t not in [t for _, t in stops(plan, day)])
    back = do(editor, new, "place", day=day, stop=place_now, title=name)
    check(back)
    assert name in [t for _, t in stops(back, day)]


def test_a_new_day_uses_other_places():
    editor, plan = start()
    new = do(editor, plan, "day", day=1)
    assert stops(new, 1) and not {t for _, t in stops(plan, 1)} & {t for _, t in stops(new, 1)}


def test_a_rainy_day_is_indoors():
    for seed in range(12):
        editor, plan = start(seed)
        try:
            new = do(editor, plan, "rainy", day=1)
        except PlanError as e:
            assert "indoor" in str(e)
            continue
        kinds = {p.title: p.type for p in random_world(seed)[2]}
        assert {kinds[t] for _, t in stops(new, 1)} <= {"Museum", "Hindu temple"}


def test_a_new_hotel_moves_every_day():
    editor, plan = start()
    new = do(editor, plan, "hotel", title="Hotel 2")
    assert new["hotels"][0]["title"] == "Hotel 2" and len(new["hotels"]) == 3
    assert "Hotel 0" not in [s["en"] for d in new["days"] for s in d["slots"]]
    known = {(s["kind"], s["en"]): s["tip"] for d in plan["days"] for s in d["slots"]}
    first_stops = [d["slots"][0] for d in new["days"][1:]]  # breakfast is now reached from another hotel
    assert all(s["tip"] != known.get((s["kind"], s["en"])) for s in first_stops)
    assert [stops(new, i) and {t for _, t in stops(new, i)} for i in range(3)] == \
           [stops(plan, i) and {t for _, t in stops(plan, i)} for i in range(3)]


def test_a_new_hotel_keeps_the_rules_on_longer_trips():
    moved = 0
    for seed in range(40):
        editor, plan = start(seed, end=date(2027, 1, 14))
        try:
            check(do(editor, plan, "hotel", title="Hotel 2"))
            moved += 1
        except PlanError:  # too far from some places
            continue
    assert moved > 30


def test_a_typed_place_is_added():
    editor, plan = start(found=[place("Far Fort", lat=20.0), place("Blossom Park", lat=10.06, lon=77.06)])
    stop = stops(plan, 1)[0][0]
    new = do(editor, plan, "place", day=1, stop=stop, title="blossom park", typed=True)
    check(new)
    assert "Blossom Park" in [t for _, t in stops(new, 1)]
    for wrong in ("Far Fort", "Eiffel Tower", "??"):
        with pytest.raises(PlanError):
            do(editor, plan, "place", day=1, stop=stop, title=wrong, typed=True)


def test_a_closed_place_is_refused():
    shut = place("Shut Museum", "Museum", lat=10.06, lon=77.06, hours="Closed")
    editor, plan = start(found=[shut])
    with pytest.raises(PlanError, match="does not fit"):
        do(editor, plan, "place", day=1, stop=stops(plan, 1)[0][0], title="Shut Museum", typed=True)


def test_wrong_requests_get_a_clear_error():
    editor, plan = start()
    hotel_stop = 1  # arriving at the hotel
    for more in (dict(action="place", day=0, stop=hotel_stop, title="Sight 1"), dict(action="day", day=5),
                 dict(action="place", day=1, stop=20, title="x"), dict(action="hotel", title="Nowhere"),
                 dict(action="place", day=1, stop=stops(plan, 1)[0][0], title="Not listed")):
        with pytest.raises(PlanError):
            do(editor, plan, **more)


def test_tickets_round_trip_and_refuse_edits():
    editor, plan = start()
    ticket = plan["ticket"]
    assert tickets.pack(tickets.unpack(ticket, "s"), "s") == ticket
    assert len(ticket) < 300_000
    for bad in (ticket[:50] + ("A" if ticket[50] != "A" else "B") + ticket[51:], ticket.partition(".")[0], "", "é.é"):
        with pytest.raises(PlanError):
            tickets.unpack(bad, "s")
    with pytest.raises(PlanError):
        tickets.unpack(ticket, "another secret")


def test_long_visits_do_not_push_lunch_away():
    hotel, food, _ = random_world(5)
    big = place("Big Park", "National park", lat=10.06, lon=77.06)
    slots = scheduling.arrange_day(trip(end=date(2027, 1, 12)), 1, hotel, food, set(), 300, Roads(), [big], {})
    assert [s.kind for s in slots].count("lunch") == 1


def test_change_api_has_its_own_limit_and_gives_back_failures(client, monkeypatch):  # noqa: F811
    from app import config, main
    main.app.state.planner = Planner(World(), Writer(), "s")
    monkeypatch.setattr(config.get_settings(), "changes_per_visitor", 1)
    plan = client.post("/plan", json=BODY).json()
    ticket, stop = plan["ticket"], stops(plan, 1)[0][0]
    options = client.post("/options", json={"ticket": ticket, "day": 1, "stop": stop}).json()["options"]
    assert 0 < len(options) <= 4
    bad = client.post("/change", json={"ticket": "x.y", "action": "day", "day": 1})
    assert bad.status_code == 409 and "plan the trip again" in bad.json()["detail"]
    body = {"ticket": ticket, "action": "place", "day": 1, "stop": stop, "title": options[0]["title"]}
    assert client.post("/change", json=body).status_code == 200
    assert client.post("/change", json=body).status_code == 429
    assert client.post("/plan", json=BODY).status_code == 200  # planning has a separate limit


def test_the_page_is_served(client):  # noqa: F811
    page = client.get("/")
    assert page.status_code == 200 and 'id="sf"' in page.text and "YOUR-APP" not in page.text
