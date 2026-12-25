"""Runs one trip: search, rank, schedule, write, check."""
import asyncio
import json
import re
from datetime import date

import httpx

from . import checks, ranking, scheduling
from .config import VERSION
from .models import Place, PlanError, RunStats, Slot, TripRequest
from .sarvam import Sarvam
from .search import Search, snippets

TRIES = 3
FAILURES = (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError)


def describe(p: Place) -> str:
    text = f"{p.title} | {p.type} | rating {p.rating} from {p.reviews} reviews"
    return f"{text} | {p.description}" if p.description else text


def weather_text(w: dict | None) -> str:
    if not w:
        return "No weather data."
    label = "Actual weather around the same dates last year (not a forecast): " if w["past"] else "Forecast: "
    return label + "; ".join(f"day {i} {d['lo']}-{d['hi']}C rain {d['mm']}mm" for i, d in enumerate(w["days"], 1))


class Planner:
    def __init__(self, search: Search, sarvam: Sarvam):
        self.search, self.sarvam = search, sarvam

    async def plan(self, trip: TripRequest, stats: RunStats) -> dict:
        try:
            groups, web = await asyncio.gather(self.search.places(trip, stats), self.search.web(trip, stats))
        except FAILURES as e:
            raise PlanError("The search service did not reply. Please try again.") from e
        if len(groups) < 6 or len(web) < 6:
            raise PlanError("The search service sent an incomplete reply. Please try again.")
        stays = ranking.hotels(groups[0] + groups[1])[:5]
        food = ranking.restaurants(groups[2] + groups[3])[:24]
        sights = ranking.sights(groups[4] + groups[5], trip.destination)[:trip.days * 4 + 6]
        if not stays or not sights:
            raise PlanError("Not enough places were found there. Check the spelling or try a nearby town.")
        hotel = stays[0]
        weather, origin = await asyncio.gather(self.search.weather(hotel, trip, stats),
                                               self.search.locate(trip.city, stats))
        road_km = round(ranking.distance_km(origin, hotel) * 1.3) if origin else None
        schedule = scheduling.build_schedule(trip, hotel, food, sights, road_km)

        gate = asyncio.Semaphore(4)  # stay within the provider's rate limit
        info = self._info(trip, road_km)
        jobs = [asyncio.create_task(self._overview(trip, info, hotel, schedule, web, weather, stats, gate))]
        jobs += [asyncio.create_task(self._day(trip, info, i, schedule, web, weather, stats, gate))
                 for i in range(trip.days)]
        try:
            overview, *days = await asyncio.gather(*jobs)
        except PlanError:
            for job in jobs:
                job.cancel()
            await asyncio.gather(*jobs, return_exceptions=True)
            raise

        facts = json.dumps(web, ensure_ascii=False)
        numbers = checks.unsupported_train_numbers([overview, days], facts)
        return {
            "version": VERSION, "on": str(date.today()),
            "q": {"state": trip.state, "city": trip.city, "dest": trip.destination, "lang": trip.language,
                  "d1": str(trip.start), "d2": str(trip.end), "n": trip.days, "pax": trip.travellers,
                  "ints": trip.interests},
            "o": overview, "days": days, "w": weather,
            "hotels": [self._card(p) for p in stays],
            "src": [[o["title"], o["link"]] for r in web for o in r.get("organic", [])[:2]
                    if str(o.get("link", "")).startswith("http") and o.get("title")],
            "warnings": {"train_numbers": numbers}, "road_km": road_km,
        }

    @staticmethod
    def _card(p: Place) -> dict:
        return {"title": p.title, "rating": p.rating, "ratingCount": p.reviews, "address": p.address,
                "phone": p.phone, "website": p.website, "img": p.image, "type": p.type}

    @staticmethod
    def _info(trip: TripRequest, road_km: int | None) -> str:
        text = (f"Trip: from {trip.city}, {trip.state} to {trip.destination}, {trip.start} to {trip.end}, "
                f"{trip.days} days, {trip.travellers} travellers.")
        if road_km:
            text += f" Road distance is roughly {road_km} km."
        if trip.interests:
            text += f" Interests: {', '.join(trip.interests)}."
        return f"{text} Output language: {trip.language}."

    async def _overview(self, trip, info, hotel, schedule, web, weather, stats, gate) -> dict:
        names = "; ".join(", ".join(s.place.title for s in d if s.kind == "visit") for d in schedule)
        request = (
            f"{info} The chosen hotel is {hotel.title}. Places in the plan: {names}. Each getting_there option must "
            "be a sensible real route by the mode it names: a train option goes to the nearest railhead and then by "
            "road, a flight option to the nearest airport and then by road. Name a specific train, bus operator or "
            "flight only if the FACTS state that it serves that exact station; otherwise just write train, bus or "
            "flight and the station name. Say whether each fare is per person or per vehicle. In costs, divide "
            f"vehicle fares by the {trip.travellers} travellers and the room price by 2.")
        parts = [("CHOSEN HOTEL", describe(hotel)), ("TRAIN", snippets(web[0], 7)), ("FLIGHT", snippets(web[1], 6)),
                 ("BUS AND ROAD", snippets(web[2], 7)), ("LOCAL TRANSPORT", snippets(web[3], 7)),
                 ("EVENTS AND SEASON", snippets(web[4], 6)),
                 ("WEATHER (night low to afternoon high)", weather_text(weather))]
        facts = "\n".join(f"{a}\n{b}" for a, b in parts)
        for _ in range(TRIES):
            try:
                async with gate:
                    content = await self.sarvam.write("overview", trip.language, request, facts)
                data = json.loads(content[content.index("{"):content.rindex("}") + 1])
                if (data.get("summary") and isinstance(data.get("getting_there"), list) and data["getting_there"]
                        and checks.in_language(data, trip.language)):
                    return data
                stats.retry("overview:failed_check")
            except FAILURES as e:
                stats.retry(e)
        raise PlanError("The trip overview could not be written. Please try again.")

    async def _day(self, trip, info, i, schedule, web, weather, stats, gate) -> dict:
        slots, day = schedule[i], trip.date_of(i)
        request = (f"{info} Write day {i + 1} of {trip.days}, {day:%A} {day.day} {day:%B %Y}. The schedule is fixed: "
                   f"return one item for each of the {len(slots)} slot ids.")
        lines = []
        for s in slots:
            travel = (f" | from previous stop {s.leg.km} km, about {s.leg.minutes} min by taxi or auto"
                      if s.leg else "")
            lines.append(f"id {s.id} | {scheduling.clock(s.start)} | {s.kind} | {describe(s.place)}{travel}"
                         f" | time there {s.minutes} min")
        parts = [("SCHEDULE", "\n".join(lines)), ("ENTRY FEES", snippets(web[5], 9)),
                 ("LOCAL TRANSPORT RATES", snippets(web[3], 4)), ("WEATHER", weather_text(weather))]
        if i in (0, trip.days - 1):
            parts.append((f"TRAVEL TO AND FROM {trip.city}", snippets(web[2], 4) + "\n" + snippets(web[0], 3)))
        facts = "\n".join(f"{a}\n{b}" for a, b in parts)

        items: dict[int, dict] = {}
        extra = {"title": "", "evening_note": "", "day_cost": ""}
        for attempt in range(TRIES):
            missing = [s.id for s in slots if s.id not in items]
            if not missing:
                break
            ask = f" Now return items only for slot ids {', '.join(map(str, missing))}." if attempt else ""
            if attempt:
                stats.retry(f"day:{len(missing)}_missing")
            try:
                async with gate:
                    content = await self.sarvam.write("day", trip.language, request + ask, facts)
            except FAILURES as e:
                stats.errors.append(type(e).__name__)
                continue
            for item in checks.read_items(content):
                number = re.sub(r"\D", "", str(item.get("id")))
                if number and int(number) in missing and checks.valid_item(item, trip.language):
                    items.setdefault(int(number), item)
            for name in extra:
                extra[name] = extra[name] or checks.read_field(content, name)[:600]
        if len(items) < len(slots) / 2:
            raise PlanError(f"Day {i + 1} could not be written. Please try again.")
        return {"title": extra["title"] or trip.destination, "note": extra["evening_note"],
                "cost": extra["day_cost"], "slots": [self._slot(s, items.get(s.id), day) for s in slots]}

    @staticmethod
    def _slot(s: Slot, item: dict | None, day: date) -> dict:
        text = item or {}
        return {"kind": s.kind, "at": scheduling.clock(s.start), "start": s.start, "dur": s.minutes,
                "leg": {"km": s.leg.km, "min": s.leg.minutes} if s.leg else None,
                "en": s.place.title, "name": text.get("name") or s.place.title,
                "activity": text.get("activity") or s.place.description or s.place.type,
                "travel": text.get("travel", "") if s.leg else "", "dish": text.get("dish", ""),
                "price": text.get("price", ""), "fee": text.get("fee", "") if s.kind == "visit" else "",
                "tip": text.get("tip", ""), "rating": s.place.rating, "ratingCount": s.place.reviews,
                "hr": s.place.hours_text(day), "open": scheduling.is_open(s.place, day, s.start, s.end),
                "written": item is not None}
