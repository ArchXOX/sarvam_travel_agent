"""Builds the timetable in code. The language model never chooses times or places.

Every stop starts after the previous one ends plus travel time, sights and restaurants
are only used while open, and no sight or restaurant is used twice.
"""
import math
import re
from datetime import date

from .models import Leg, Place, Slot, TripRequest
from .ranking import distance_km, score

ALL_DAY = [(0, 1440)]
FAR_KM = 250        # beyond this, assume travel overnight or by early flight
AREA_KM = 55        # how far from the hotel a sight may be
MEAL = 60

INTERESTS = {
    "Nature": r"park|garden|fall|lake|view|sanct|hill|tea|dam|forest",
    "Temples": r"temple|church|mosque|gurud|monast|worship",
    "Beaches": r"beach",
    "History": r"fort|palace|museum|histor|monument|heritage",
    "Adventure": r"adventure|trek|zip|raft|sport",
    "Shopping": r"market|mall|shop",
    "Family friendly": r"park|zoo|garden|museum|beach",
}


def leg(a: Place, b: Place) -> Leg:
    """Road estimate: straight line x 1.5 at 22 km/h, at least 10 minutes."""
    km = distance_km(a, b) * 1.5
    return Leg(km=max(0.5, round(km * 2) / 2), minutes=max(10, math.ceil(km / 22 * 12) * 5))


def clock(minutes: int) -> str:
    h, m = divmod(minutes, 60)
    return f"{h % 12 or 12}:{m:02d} {'AM' if h % 24 < 12 else 'PM'}"


def open_times(text: str) -> list[tuple[int, int]]:
    """'9 AM–1 PM, 4–8 PM' -> [(540, 780), (960, 1200)]. Closed -> []. Unknown -> all day."""
    if not text or re.search(r"24 hours", text, re.I):
        return ALL_DAY
    if re.search(r"closed", text, re.I):
        return []
    spans = []
    for part in text.split(","):
        t = [[int(h) % 12 * 60 + int(m or 0), (ap or "").upper()]
             for h, m, ap in re.findall(r"(\d{1,2})(?::(\d\d))?\s*(AM|PM)?", part, re.I)]
        if len(t) != 2:
            continue
        t[0][1] = t[0][1] or t[1][1]
        start, end = (v + (720 if ap == "PM" else 0) for v, ap in t)
        spans.append((start, end if end > start else 1440))
    return spans or ALL_DAY


def is_open(p: Place, day: date, start: int, end: int) -> bool:
    return any(a <= start and end <= b for a, b in open_times(p.hours_text(day)))


def first_fit(p: Place, day: date, earliest: int, minutes: int, latest_end: int) -> int | None:
    """The earliest start at or after `earliest` that fits inside opening hours."""
    for a, b in sorted(open_times(p.hours_text(day))):
        start = math.ceil(max(earliest, a) / 5) * 5
        if start + minutes <= min(b, latest_end):
            return start
    return None


def visit_minutes(p: Place) -> int:
    text = f"{p.type} {p.title}".lower()
    if re.search(r"national park|sanctuary|safari|trek|adventure|zoo|theme", text):
        return 150
    if re.search(r"beach|fort|palace|lake|estate|garden|dam", text):
        return 105
    if re.search(r"museum|waterfall|falls|market", text):
        return 80
    return 60


def appeal(p: Place, interests: list[str]) -> float:
    value = score(p) + 0.22 * math.log10(max(p.reviews, 1))
    for name in interests:
        if name in INTERESTS and re.search(INTERESTS[name], f"{p.type} {p.title}", re.I):
            value += 0.35
    return value


def group_by_day(trip: TripRequest, hotel: Place, places: list[Place], far: bool):
    """Near sights go on travel days. The rest are swept by compass direction to cut travel."""
    n = trip.days
    if n == 1:
        sizes = [2 if far else 3]
    else:
        sizes = [2] + [4] * (n - 2) + [2]
    chosen = sorted(places, key=lambda p: appeal(p, trip.interests), reverse=True)[:sum(sizes)]
    near = sorted(chosen, key=lambda p: distance_km(hotel, p))
    edge = sizes[0] + (sizes[-1] if n > 1 else 0)
    ends, middle = near[:edge], near[edge:]
    middle.sort(key=lambda p: math.atan2(p.lat - hotel.lat, p.lon - hotel.lon))
    days = []
    for i, size in enumerate(sizes):
        source = ends if i in (0, n - 1) else middle
        days.append(source[:size])
        del source[:size]
    used = {id(p) for d in days for p in d}
    return days, [p for p in places if id(p) not in used]


class DayBuilder:
    def __init__(self, day: date, hotel: Place, food: list[Place], used_food: set[str]):
        self.day, self.hotel, self.food, self.used_food = day, hotel, food, used_food
        self.here, self.slots = hotel, []

    @property
    def time(self) -> int:
        return self.slots[-1].end if self.slots else 0

    def add(self, kind: str, place: Place, start: int, minutes: int) -> None:
        travel = leg(self.here, place) if place is not self.here else None
        self.slots.append(Slot(len(self.slots) + 1, kind, place, start, minutes, travel))
        self.here = place

    def arrival(self, place: Place, leave: int) -> int:
        extra = leg(self.here, place).minutes if place is not self.here else 0
        return math.ceil((leave + extra) / 5) * 5

    def meal(self, kind: str, leave: int) -> None:
        """Best unused restaurant nearby that is open on arrival, otherwise eat at the hotel."""
        options = []
        for p in self.food:
            start = self.arrival(p, leave)
            if p.title not in self.used_food and is_open(p, self.day, start, start + MEAL):
                options.append((score(p) - distance_km(self.here, p) * 0.05, start, p))
        if options:
            _, start, place = max(options, key=lambda o: o[0])
            self.used_food.add(place.title)
        else:
            place, start = self.hotel, self.arrival(self.hotel, leave)
        self.add(kind, place, start, MEAL)

    def next_visit(self, options: list[Place], leave: int, latest_end: int, max_wait: int):
        found = []
        for p in options:
            start = first_fit(p, self.day, self.arrival(p, leave), visit_minutes(p), latest_end)
            if start is not None and start - leave <= max_wait:
                found.append((start - leave, start, p))
        return min(found, key=lambda f: f[0]) if found else None


def build_schedule(trip: TripRequest, hotel: Place, food: list[Place], places: list[Place],
                   road_km: int | None) -> list[list[Slot]]:
    far = road_km is None or road_km > FAR_KM
    nearby = [p for p in places if distance_km(hotel, p) < AREA_KM]
    days, spare = group_by_day(trip, hotel, nearby, far)
    spare.sort(key=lambda p: appeal(p, trip.interests), reverse=True)
    used_food: set[str] = set()
    result = []

    for i, todo in enumerate(days):
        first, last = i == 0, i == trip.days - 1
        d = DayBuilder(trip.date_of(i), hotel, food, used_food)
        if last:
            day_end = 1020 if trip.days == 1 else 870 if far else 960
        else:
            day_end = 1110

        lunch = False
        if first:
            arrive = 750 if far else min(780, math.ceil((420 + road_km / 45 * 60) / 15) * 15)
            d.add("arrive", hotel, arrive, 45)
            if d.time <= 870:
                d.meal("lunch", max(d.time, 720))
                lunch = True
        else:
            d.meal("breakfast", 480)

        visits = 0
        while visits < 5 and d.time < day_end - 45:
            if not lunch and d.time >= 735:
                d.meal("lunch", d.time)
                lunch = True
                continue
            leave = max(d.time, 540)
            latest = day_end if last else day_end + 30
            pick, source = d.next_visit(todo, leave, latest, 240), todo
            if pick is None or pick[0] > 100:
                other = d.next_visit(spare[:10], leave, latest, 70)
                if other:
                    pick, source = other, spare
            if pick is None:
                break
            _, start, place = pick
            source.remove(place)
            d.add("visit", place, start, visit_minutes(place))
            visits += 1

        if not lunch and d.time < 900:
            d.meal("lunch", max(d.time, 735))
        if last:
            d.add("depart", hotel, max(d.arrival(hotel, d.time), day_end + 30), 30)
        else:
            back = d.arrival(hotel, d.time)
            if d.here is not hotel and back < 1110:
                d.add("rest", hotel, back, 60)
            d.meal("dinner", max(d.time, 1140))
        result.append(d.slots)
    return result
