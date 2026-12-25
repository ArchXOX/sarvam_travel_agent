"""Changes to a finished plan. Only the stops that a change touches are written again."""
import asyncio
import re
from typing import Literal

from pydantic import BaseModel, Field

from . import checks, costs, ranking, scheduling, tickets
from .models import Place, PlanError, RunStats
from .planner import FAILURES, TRIES, Planner, describe
from .roads import Roads

MEALS = ("breakfast", "lunch", "dinner")
INDOOR = re.compile(r"museum|palace|temple|church|cathedral|basilica|mosque|gurud|monaster|gallery|mall|aquarium|"
                    r"planetarium|science cent|cultural cent|theat|indoor|ashram|handicraft|emporium", re.I)
OUTDOOR = re.compile(r"view\s?point|waterfall|beach|trek|garden|park|lake|dam\b|ghat|rafting|zip", re.I)


class Look(BaseModel):
    ticket: str = Field(max_length=1_000_000)
    day: int = Field(ge=0, le=6)
    stop: int = Field(ge=1, le=20)


class Change(BaseModel):
    ticket: str = Field(max_length=1_000_000)
    action: Literal["place", "remove", "day", "rainy", "hotel"]
    day: int = Field(default=0, ge=0, le=6)
    stop: int = Field(default=1, ge=1, le=20)
    title: str = Field(default="", max_length=120)
    typed: bool = False  # True when the visitor typed the name instead of choosing one


class Editor:
    def __init__(self, planner: Planner):
        self.planner, self.search, self.sarvam = planner, planner.search, planner.sarvam

    async def _open(self, ticket: str, stats: RunStats) -> tuple[dict, Roads]:
        state = tickets.unpack(ticket, self.planner.secret)
        return state, await self.search.roads(state["places"], stats)

    @staticmethod
    def _slot(state: dict, day: int, stop: int):
        if day >= len(state["schedule"]) or stop > len(state["schedule"][day]):
            raise PlanError("That stop is not in the plan.")
        slot = state["schedule"][day][stop - 1]
        if slot.kind != "visit" and slot.kind not in MEALS:
            raise PlanError("That stop cannot be changed. You can change the hotel instead.")
        return slot

    @staticmethod
    def _arranger(state: dict, roads: Roads, day: int, meals: dict[str, Place], max_wait: int = 240):
        """A function that rebuilds this day from a list of sights, or returns None if they do not fit."""
        taken = {s.place.title for i, d in enumerate(state["schedule"]) if i != day for s in d if s.kind in MEALS}
        return lambda visits: scheduling.arrange_day(state["trip"], day, state["hotels"][0], state["food"], taken,
                                                     state["road_km"], roads, visits, meals, max_wait)

    @staticmethod
    def _parts(state: dict, day: int) -> tuple[list[Place], dict[str, Place]]:
        slots = state["schedule"][day]
        return ([s.place for s in slots if s.kind == "visit"],
                {s.kind: s.place for s in slots if s.kind in MEALS and s.place is not state["hotels"][0]})

    @staticmethod
    def _unused(state: dict, kind: str, except_day: int | None = None) -> list[Place]:
        """Places of this kind that are not in the plan. `except_day` ignores what that day uses."""
        used = [s.place for i, d in enumerate(state["schedule"]) if i != except_day for s in d if s.kind == kind
                or (kind != "visit" and s.kind in MEALS)]
        titles = {p.title for p in used}
        pool = state["sights"] if kind == "visit" else state["food"]
        free = [p for p in pool if p.title not in titles]
        # Duplicate check against used places: anything dropped is another listing of a place already used.
        kept = {id(p) for p in ranking.drop_duplicates(used + free, state["trip"].destination)}
        return [p for p in free if id(p) in kept]

    def _swap(self, state: dict, roads: Roads, day: int, slot, new: Place):
        """The day with `new` in place of one stop, or None when it does not fit."""
        visits, meals = self._parts(state, day)
        if slot.kind in MEALS:
            slots = self._arranger(state, roads, day, {**meals, slot.kind: new})(visits)
            return slots if slots and any(s.kind == slot.kind and s.place is new for s in slots) else None
        at = next(i for i, p in enumerate(visits) if p is slot.place)
        rest = visits[:at] + visits[at + 1:]
        return scheduling.fit_in(new, rest, at, self._arranger(state, roads, day, meals))

    async def options(self, look: Look, stats: RunStats) -> list[dict]:
        """Up to four places that would really fit in this stop's time."""
        state, roads = await self._open(look.ticket, stats)
        slot = self._slot(state, look.day, look.stop)
        before = state["schedule"][look.day][look.stop - 2].place if look.stop > 1 else state["hotels"][0]
        interests = state["trip"].interests

        def value(p: Place) -> float:
            good = scheduling.appeal(p, interests) if slot.kind == "visit" else ranking.score(p)
            return good - roads.leg(before, p).minutes * 0.015
        found = []
        for p in sorted(self._unused(state, slot.kind), key=value, reverse=True):
            if self._swap(state, roads, look.day, slot, p):
                away = roads.leg(before, p)
                found.append({"title": p.title, "type": p.type, "rating": p.rating, "ratingCount": p.reviews,
                              "km": away.km, "min": away.minutes})
            if len(found) == 4:
                break
        return found

    async def _typed_place(self, state: dict, change: Change, slot, stats: RunStats) -> Place:
        trip = state["trip"]
        name = change.title.strip()
        if len(ranking.norm(name)) < 3:
            raise PlanError("Type the name of the place in English letters.")
        try:
            results = await self.search.find(name, trip.destination, stats)
        except FAILURES as e:
            raise PlanError("The place search did not reply. Please try again.") from e
        ignore = ranking.COMMON | set(ranking.norm(trip.destination).split())
        wanted = {w for w in ranking.norm(name).split() if w not in ignore} or set(ranking.norm(name).split())
        for p in results:
            if wanted & set(ranking.norm(p.title).split()) and ranking.distance_km(p, state["hotels"][0]) < 120:
                known = next((q for q in state["places"] if q.title == p.title), None)
                if known and any(s.place is known for d in state["schedule"] for s in d):
                    raise PlanError(f"{p.title} is already in your plan.")
                if known is None:
                    state["places"].append(p)
                pool = state["sights" if slot.kind == "visit" else "food"]
                if not any(q is (known or p) for q in pool):
                    pool.append(known or p)
                return known or p
        raise PlanError(f"No place called “{name}” was found near {trip.destination}. Check the spelling.")

    def _new_day(self, state: dict, roads: Roads, day: int, rainy: bool) -> list:
        """Fill the day with sights that are not used elsewhere, keeping them close together."""
        trip = state["trip"]
        current = {p.title for p in self._parts(state, day)[0]}
        options = self._unused(state, "visit", except_day=day)
        if rainy:
            options = [p for p in options if INDOOR.search(f"{p.type} {p.title}")
                       and not OUTDOOR.search(f"{p.type} {p.title}")]
        else:
            options = [p for p in options if p.title not in current]
        target = 2 if day in (0, trip.days - 1) else 4
        arrange = self._arranger(state, roads, day, {})
        visits: list[Place] = []
        slots = None
        while options and len(visits) < target:
            near = visits[-1] if visits else state["hotels"][0]
            options.sort(key=lambda p: scheduling.appeal(p, trip.interests) - roads.leg(near, p).minutes * 0.015)
            fitted = scheduling.fit_in(options.pop(), visits, None, arrange)
            if fitted:
                slots, visits = fitted, [s.place for s in fitted if s.kind == "visit"]
        if not slots:
            raise PlanError("There are not enough indoor places open that day." if rainy else
                            "There are no other places that fit on that day.")
        return slots

    async def apply(self, change: Change, stats: RunStats) -> dict:
        state, roads = await self._open(change.ticket, stats)
        trip, schedule = state["trip"], list(state["schedule"])
        days, old_hotel = [change.day], state["hotels"][0]
        if change.action != "hotel" and change.day >= trip.days:
            raise PlanError("That day is not in the plan.")

        if change.action in ("day", "rainy"):
            schedule_new = {change.day: self._new_day(state, roads, change.day, change.action == "rainy")}
        elif change.action == "hotel":
            hotel = next((p for p in state["hotels"][1:] if p.title == change.title), None)
            if hotel is None:
                raise PlanError("That hotel is not in the list.")
            state["hotels"] = [hotel] + [p for p in state["hotels"] if p is not hotel]
            days, schedule_new = list(range(trip.days)), {}
            for i in days:
                visits, meals = self._parts({**state, "hotels": [None]}, i)
                meals = {k: p for k, p in meals.items() if p in state["food"]}  # not meals at the old hotel
                slots = (scheduling.any_order(visits, self._arranger(state, roads, i, meals))
                         or scheduling.any_order(visits, self._arranger(state, roads, i, {}, 600)))
                if not slots:
                    raise PlanError(f"Day {i + 1} does not fit from that hotel, because it is too far from the places.")
                schedule_new[i] = state["schedule"][i] = slots  # so later days avoid these restaurants
        else:
            slot = self._slot(state, change.day, change.stop)
            if change.action == "remove":
                visits, meals = self._parts(state, change.day)
                if slot.kind != "visit":
                    raise PlanError("Only sights can be removed. You can change a meal instead.")
                rest = [p for p in visits if p is not slot.place]
                slots = (scheduling.any_order(rest, self._arranger(state, roads, change.day, meals))
                         or scheduling.any_order(rest, self._arranger(state, roads, change.day, meals, 600)))
            else:
                if change.typed:
                    new = await self._typed_place(state, change, slot, stats)
                    roads = await self.search.roads(state["places"], stats)
                else:
                    new = next((p for p in self._unused(state, slot.kind) if p.title == change.title), None)
                    if new is None:
                        raise PlanError("That place is not in the list.")
                slots = self._swap(state, roads, change.day, slot, new)
            if not slots:
                raise PlanError("That does not fit in this day. The place may be closed then, or too far away.")
            schedule_new = {change.day: slots}

        old = {i: schedule[i] for i in days}
        state["schedule"] = [schedule_new.get(i, d) for i, d in enumerate(schedule)]
        await self._write(state, old, old_hotel, stats)
        return self.planner.present(trip, state)

    async def _write(self, state: dict, old: dict, old_hotel: Place, stats: RunStats) -> None:
        trip, web, weather, schedule = state["trip"], state["web"], state["w"], state["schedule"]
        info, gate = self.planner._info(trip, state["road_km"]), asyncio.Semaphore(4)

        async def day(i: int) -> dict:
            # Text is still right when the place and the stop before it are the same.
            texts, before, kept, known = state["days"][i]["slots"], old_hotel.title, {}, {}
            for s, text in zip(old[i], texts):
                known[(s.kind, s.place.title, before)] = text
                before = s.place.title
            before = state["hotels"][0].title
            for s in schedule[i]:
                text = known.get((s.kind, s.place.title, before))
                if text and text["written"]:
                    kept[s.id] = text
                before = s.place.title
            if len(kept) == len(schedule[i]):  # only the times moved
                slots = [self.planner._slot(s, kept[s.id], trip.date_of(i)) for s in schedule[i]]
                return {**state["days"][i], "slots": slots}
            return await self.planner._day(trip, info, i, schedule, web, weather, stats, gate, kept)

        async def overview() -> dict:
            if state["hotels"][0] is not old_hotel:
                return await self.planner._overview(trip, info, state["road_km"], state["hotels"][0], schedule, web,
                                                    weather, stats, gate)
            return {**state["o"], **await self._introduction(state, info, stats, gate)}

        jobs = [asyncio.create_task(overview()), *(asyncio.create_task(day(i)) for i in old)]
        try:
            text, *days = await asyncio.gather(*jobs)
        except PlanError:
            for job in jobs:
                job.cancel()
            await asyncio.gather(*jobs, return_exceptions=True)
            raise
        for i, d in zip(old, days):
            state["days"][i] = d
        state["o"] = text
        text["costs"] = costs.total_costs(trip, text, state["days"], schedule)

    async def _introduction(self, state: dict, info: str, stats: RunStats, gate) -> dict:
        """A new summary that matches the changed plan. If it fails, the old one stays."""
        places = [s.place for d in state["schedule"] for s in d if s.kind == "visit"]
        facts = f"HOTEL\n{describe(state['hotels'][0])}\nPLACES NOW IN THE PLAN\n" + "\n".join(map(describe, places))
        for _ in range(TRIES - 1):
            try:
                async with gate:
                    content = await self.sarvam.write("refresh", state["trip"].language, info, facts)
                new = {k: checks.read_field(content, k) for k in ("summary", "why_visit")}
                if all(new.values()) and checks.in_language(new, state["trip"].language):
                    return new
                stats.retry("refresh:failed_check")
            except FAILURES as e:
                stats.retry(e)
        return {}
