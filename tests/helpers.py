"""Made-up places and fake services, so tests never spend credits."""
import json
import random
from datetime import date

from app.models import Place, TripRequest
from app.roads import Roads

WEEK = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
HOURS = ["9 AM–5:30 PM", "Open 24 hours", "6 AM–12 PM, 4–8 PM", "10 AM–6 PM", "8–11 AM", ""]


def trip(**changes) -> TripRequest:
    data = dict(state="Karnataka", city="Bengaluru", destination="Munnar", language="Hindi",
                start=date(2027, 1, 10), end=date(2027, 1, 12))
    return TripRequest(**{**data, **changes})


def place(title, kind="Tourist attraction", lat=10.05, lon=77.05, hours="Open 24 hours", rating=4.5, reviews=900):
    week = hours if isinstance(hours, dict) else {d: hours for d in WEEK}
    return Place(title, lat, lon, kind, rating, reviews, "A nice place.", hours=week)


def random_world(seed):
    r = random.Random(seed)

    def near(spread):
        return dict(lat=10.05 + r.uniform(-spread, spread), lon=77.05 + r.uniform(-spread, spread),
                    rating=round(r.uniform(3.8, 4.9), 1), reviews=r.randint(60, 90000))

    def week():
        closed = r.choice(WEEK + [None])
        normal = r.choice(HOURS)
        return {d: "Closed" if d == closed else normal for d in WEEK}
    kinds = ["Tourist attraction", "National park", "Museum", "Beach", "Hindu temple"]
    sights = [place(f"Sight {i}", r.choice(kinds), hours=week(), **near(0.25)) for i in range(r.randint(3, 34))]
    food = [place(f"Food {i}", "Restaurant", hours=r.choice(["7 AM–10:30 PM", "12–3 PM, 7–11 PM", "Closed"]),
                  **near(0.08)) for i in range(r.randint(0, 24))]
    return place("Hotel", "Hotel"), food, sights


class FakeSearch:
    async def roads(self, places, stats):
        return Roads()

    async def places(self, trip, stats):
        _, food, sights = random_world(3)
        hotel = place("Tea Valley Resort", "Resort hotel", rating=4.8, reviews=5000)
        return [[hotel], [], food, [], sights, []]

    async def web(self, trip, stats):
        organic = [{"title": "Guide", "link": "https://example.com", "snippet": "Train 12671 runs daily."}]
        return [{"organic": organic}] * 6

    async def weather(self, at, trip, stats):
        return {"past": True, "days": [{"hi": 24, "lo": 13, "mm": 0}] * trip.days}

    async def locate(self, city, stats):
        return place(city, lat=12.97, lon=77.59)


HINDI = "यहाँ सुबह की ताज़ी हवा में चाय के बागान देखें।"


class FakeSarvam:
    """Copies faults seen in real testing: a placeholder reply first, then only half of the stops."""

    def __init__(self, broken=False):
        self.broken, self.calls = broken, []

    async def write(self, kind, language, request, facts):
        self.calls.append((kind, request))
        if self.broken or sum(k == kind for k, _ in self.calls) == 1:
            return '{"key": "value"}'
        if kind == "overview":
            return json.dumps({"title": HINDI, "summary": HINDI, "getting_there": [{"mode": "ट्रेन 99999", "how": HINDI, "fare_number": 900}],
                               "recommended_number": 1, "room_price": 5000})
        ids = [int(x.split(" |")[0]) for x in facts.split("\nid ")[1:]]
        if "Now return items only" in request:
            ids = [int(n) for n in request.split("slot ids ")[-1].rstrip(".").split(",")]
        else:
            ids = ids[: len(ids) // 2]
        items = [{"id": i, "name": "जगह", "activity": HINDI, "tip": HINDI, "dish": "इडली", "price": "₹200", "fee": "₹50"} for i in ids]
        return json.dumps({"title": HINDI, "items": items, "day_cost": "₹900", "evening_note": HINDI})
