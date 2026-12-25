"""Plan the test trips for real and save every result.

python -m scripts.record 3        the first 3 test trips
python -m scripts.record          all of them, skipping any already done for this version
python -m scripts.record --redo   all of them again
"""
import asyncio
import json
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import httpx

from app import config
from app.models import PlanError, RunStats, TripRequest
from app.planner import Planner
from app.recording import latest_runs, save_run
from app.sarvam import Sarvam
from app.search import Search


def load_cases() -> list[tuple[str, TripRequest]]:
    cases = []
    for c in json.loads(Path("scripts/cases.json").read_text("utf-8")):
        start = date.fromisoformat(c["start"])
        trip = TripRequest(state=c["state"], city=c["city"], destination=c["destination"], language=c["language"],
                           start=start, end=start + timedelta(days=c["days"] - 1))
        cases.append((f"{trip.city} to {trip.destination} {trip.days}d {trip.language}", trip))
    return cases


async def main(limit: int | None, redo: bool) -> None:
    settings = config.get_settings()
    if not settings.serper_api_key or not settings.sarvam_api_key:
        sys.exit("Add SERPER_API_KEY and SARVAM_API_KEY to your .env file first.")
    settings.cache_hours = 24 * 90  # reuse searches, so versions are compared on the same facts
    finished = {} if redo else latest_runs().get(config.VERSION, {})
    cases = load_cases()[:limit]
    async with httpx.AsyncClient() as client:
        search = Search(client, settings)
        planner = Planner(search, Sarvam(client, settings), "test runs")
        for number, (case, trip) in enumerate(cases, 1):
            label = f"{number}/{len(cases)} {case}"
            if case in finished and finished[case]["ok"] and finished[case].get("facts") is not None:
                print("done  ", label)
                continue
            stats, plan, facts, error, began = RunStats(), None, None, "", time.perf_counter()
            try:
                # Search first, outside the timer, so saved and live searches do not affect the speed.
                places, web = await search.places(trip, RunStats()), await search.web(trip, RunStats())
                facts = json.dumps([[[p.title, p.address, p.description] for g in places for p in g], web],
                                   ensure_ascii=False)
                began = time.perf_counter()
                plan = await planner.plan(trip, stats)
            except (PlanError, httpx.HTTPError, ValueError) as e:
                error = str(e) if isinstance(e, PlanError) else type(e).__name__
            save_run("runs", case, plan, time.perf_counter() - began, stats, error, facts)
            print("OK    " if plan else "FAILED", label, error)


if __name__ == "__main__":
    numbers = [a for a in sys.argv[1:] if a.isdigit()]
    asyncio.run(main(int(numbers[0]) if numbers else None, "--redo" in sys.argv))
