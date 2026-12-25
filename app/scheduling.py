"""Builds the timetable in code. The language model never chooses times or places.

Every stop starts after the previous one ends plus travel time, sights and restaurants
are only used while open, and no sight or restaurant is used twice.
"""
import math
import re
from datetime import date
from functools import lru_cache
from itertools import permutations

from .models import Place, Slot, TripRequest
from .ranking import score
from .roads import Roads

ALL_DAY = [(0, 1440)]
EVENING = re.compile(r"\ba+r+a?ti\b|light and sound|sound and light", re.I)
EVENING_HOURS = (1020, 1200)  # evening ceremonies: arrive from 5 PM
FAR_KM = 250        # beyond this, assume travel overnight or by early flight
AREA_MINUTES = 120  # how far from the hotel a sight may be
MEAL_MINUTES = 40   # how far to travel for a meal
KEEP_MINUTES = 75   # how far to travel for a restaurant the visitor chose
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


def clock(minutes: int) -> str:
    h, m = divmod(minutes, 60)
    return f"{h % 12 or 12}:{m:02d} {'AM' if h % 24 < 12 else 'PM'}"


@lru_cache(maxsize=4096)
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


def available(p: Place, day: date) -> list[tuple[int, int]]:
    """Opening hours, limited to the evening for events such as the Ganga aarti."""
    spans = open_times(p.hours_text(day))
    if not EVENING.search(p.title):
        return spans
    low, high = EVENING_HOURS
    return [(max(a, low), min(b, high)) for a, b in spans if max(a, low) < min(b, high)]


def is_open(p: Place, day: date, start: int, end: int) -> bool:
    return any(a <= start and end <= b for a, b in available(p, day))


def first_fit(p: Place, day: date, earliest: int, minutes: int, latest_end: int) -> int | None:
    """The earliest start at or after `earliest` that fits inside opening hours."""
    for a, b in sorted(available(p, day)):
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


def group_by_day(trip: TripRequest, hotel: Place, places: list[Place], far: bool, roads: Roads):
    """Near sights go on travel days. The rest are swept by compass direction to cut travel."""
    n = trip.days
    if n == 1:
        sizes = [2 if far else 3]
    else:
        sizes = [2] + [4] * (n - 2) + [2]
    chosen = sorted(places, key=lambda p: appeal(p, trip.interests), reverse=True)[:sum(sizes)]
    near = sorted(chosen, key=lambda p: roads.leg(hotel, p).minutes)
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
    def __init__(self, day: date, hotel: Place, food: list[Place], used_food: set[str], roads: Roads):
        self.roads = roads
        self.day, self.hotel, self.food, self.used_food = day, hotel, food, used_food
        self.here, self.slots = hotel, []
        self.lunch = False
        self.fixed: dict[str, Place] = {}  # restaurants to keep, by meal

    @property
    def time(self) -> int:
        return self.slots[-1].end if self.slots else 0

    def add(self, kind: str, place: Place, start: int, minutes: int) -> None:
        travel = self.roads.leg(self.here, place) if place is not self.here else None
        self.slots.append(Slot(len(self.slots) + 1, kind, place, start, minutes, travel))
        self.here = place

    def arrival(self, place: Place, leave: int) -> int:
        extra = self.roads.leg(self.here, place).minutes if place is not self.here else 0
        return math.ceil((leave + extra) / 5) * 5

    def meal(self, kind: str, leave: int) -> None:
        """A good unused restaurant that is close and open on arrival, otherwise eat at the hotel."""
        if kind in self.fixed:
            place = self.fixed[kind]
            start = self.arrival(place, leave)
            if start - leave <= KEEP_MINUTES and is_open(place, self.day, start, start + MEAL):
                self.used_food.add(place.title)
                self.add(kind, place, start, MEAL)
                return
        kept = {p.title for p in self.fixed.values()}  # set aside for another meal
        options = []
        for p in self.food:
            start = self.arrival(p, leave)
            if p.title not in self.used_food | kept and is_open(p, self.day, start, start + MEAL):
                options.append((start - leave, start, p))
        hotel_start = self.arrival(self.hotel, leave)
        close = [o for o in options if o[0] <= MEAL_MINUTES]
        if close:
            _, start, place = max(close, key=lambda o: score(o[2]) - o[0] * 0.02)
        else:  # nothing close: whichever is quicker, the nearest restaurant or the hotel
            _, start, place = min(options + [(hotel_start - leave, hotel_start, self.hotel)], key=lambda o: o[0])
        if place is not self.hotel:
            self.used_food.add(place.title)
        self.add(kind, place, start, MEAL)

    def begin(self, first: bool, last: bool, far: bool, road_km: int | None) -> int:
        """Adds the start of the day and returns when sightseeing should end."""
        if first:
            arrive = 750 if far else min(780, math.ceil((420 + road_km / 45 * 60) / 15) * 15)
            self.add("arrive", self.hotel, arrive, 45)
            if 690 <= self.time <= 870:  # earlier arrivals see a sight before lunch
                self.have_lunch(max(self.time, 720))
        else:
            self.meal("breakfast", 480)
        if not last:
            return 1110
        return 1020 if first else 870 if far else 960

    def have_lunch(self, leave: int) -> None:
        self.meal("lunch", leave)
        self.lunch = True

    def finish(self, last: bool, day_end: int) -> list[Slot]:
        """Adds a late lunch if needed, free time, and dinner or the journey home."""
        if not self.lunch and 735 - self.arrival(self.hotel, self.time) > 60:  # free time before lunch
            back = self.arrival(self.hotel, self.time)
            self.add("rest", self.hotel, back, 735 - back)
        if not self.lunch and self.time < 900:
            self.have_lunch(max(self.time, 735))
        back = self.arrival(self.hotel, self.time)
        if last:  # head home early when there is nothing left to see
            self.add("depart", self.hotel, min(max(back, day_end + 30), back + 60), 30)
        else:
            if back < 1065:
                self.add("rest", self.hotel, back, max(60, 1125 - back))
            self.meal("dinner", max(self.time, 1095))
        return self.slots

    def next_visit(self, options: list[Place], leave: int, latest_end: int, max_wait: int):
        found = []
        for p in options:
            start = first_fit(p, self.day, self.arrival(p, leave), visit_minutes(p), latest_end)
            if start is not None and start - leave <= max_wait:
                found.append((start - leave, start, p))
        return min(found, key=lambda f: f[0]) if found else None


def build_schedule(trip: TripRequest, hotel: Place, food: list[Place], places: list[Place],
                   road_km: int | None, roads: Roads | None = None) -> list[list[Slot]]:
    roads = roads or Roads()
    far = road_km is None or road_km > FAR_KM
    nearby = [p for p in places if roads.leg(hotel, p).minutes <= AREA_MINUTES] or places
    days, spare = group_by_day(trip, hotel, nearby, far, roads)
    spare.sort(key=lambda p: appeal(p, trip.interests), reverse=True)
    used_food: set[str] = set()
    result = []

    for i, todo in enumerate(days):
        first, last = i == 0, i == trip.days - 1
        d = DayBuilder(trip.date_of(i), hotel, food, used_food, roads)
        day_end = d.begin(first, last, far, road_km)
        # Share the sights out, so early days do not use up everything.
        left = len(spare) + sum(len(x) for x in days[i:])
        most = min(5, max(len(todo), math.ceil(left / (trip.days - i))))
        visits = 0
        while visits < most and d.time < day_end - 45:
            if not d.lunch and d.time >= 735:
                d.have_lunch(d.time)
                continue
            leave = max(d.time, 540)
            latest = day_end if last else day_end + 30
            pick, source = d.next_visit(todo, leave, latest, 240), todo
            if pick is None or pick[0] > 100:
                other = d.next_visit(spare, leave, latest, 70)
                if other:
                    pick, source = other, spare
            if pick is None:
                break
            _, start, place = pick
            if not d.lunch and d.time >= 600 and start + visit_minutes(place) > 840:
                d.have_lunch(max(d.time, 720))  # a long visit would push lunch past 2 PM
                continue
            source.remove(place)
            d.add("visit", place, start, visit_minutes(place))
            visits += 1

        result.append(d.finish(last, day_end))
    return result


def arrange_day(trip: TripRequest, i: int, hotel: Place, food: list[Place], used_food: set[str], road_km: int | None,
                roads: Roads, visits: list[Place], meals: dict[str, Place],
                max_wait: int = 240) -> list[Slot] | None:
    """One day with exactly these sights in this order, or None when they do not fit."""
    first, last = i == 0, i == trip.days - 1
    d = DayBuilder(trip.date_of(i), hotel, food, set(used_food), roads)
    d.fixed = meals
    day_end = d.begin(first, last, road_km is None or road_km > FAR_KM, road_km)
    latest = day_end + 60
    for place in visits:
        for _ in range(2):  # the second try is after lunch
            leave = max(d.time, 540)
            start = first_fit(place, d.day, d.arrival(place, leave), visit_minutes(place), latest)
            due = d.time >= 735 or (d.time >= 600 and (start or 1440) + visit_minutes(place) > 840)
            if d.lunch or not due:
                break
            d.have_lunch(max(d.time, 720))
        if start is None or start - leave > max_wait:
            return None
        d.add("visit", place, start, visit_minutes(place))
    return d.finish(last, day_end)


def any_order(visits: list[Place], arrange) -> list[Slot] | None:
    """The same sights in their usual order if that works, otherwise in the order with least travel."""
    if slots := arrange(visits):
        return slots
    found = [slots for order in permutations(visits[:5]) if (slots := arrange(list(order)))]
    return min(found, key=travel_time) if found else None


def travel_time(slots: list[Slot]) -> int:
    return sum(s.leg.minutes for s in slots if s.leg)


def fit_in(place: Place, visits: list[Place], prefer: int | None, arrange) -> list[Slot] | None:
    """Add a sight to a day: at the preferred position if possible, else where it adds least travel."""
    def attempt(at):
        return arrange(visits[:at] + [place] + visits[at:])
    if prefer is not None and (slots := attempt(prefer)):
        return slots
    found = [slots for at in range(len(visits) + 1) if (slots := attempt(at))]
    return min(found, key=travel_time) if found else None
