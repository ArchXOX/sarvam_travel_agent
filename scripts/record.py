"""Plan the test trips for real and save every result.  Usage: python -m scripts.record [how many]"""
import asyncio
import json
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import httpx

from app.config import get_settings
from app.models import PlanError, RunStats, TripRequest
from app.planner import Planner
from app.recording import save_run
from app.sarvam import Sarvam
from app.search import Search


async def main(limit: int) -> None:
    settings = get_settings()
    if not settings.serper_api_key or not settings.sarvam_api_key:
        sys.exit("Add SERPER_API_KEY and SARVAM_API_KEY to your .env file first.")
    settings.cache_hours = 24 * 90  # reuse searches, so versions are compared on the same facts
    cases = json.loads(Path("scripts/cases.json").read_text("utf-8"))[:limit]
    async with httpx.AsyncClient() as client:
        planner = Planner(Search(client, settings), Sarvam(client, settings))
        for c in cases:
            start = date.fromisoformat(c["start"])
            trip = TripRequest(state=c["state"], city=c["city"], destination=c["destination"],
                               language=c["language"], start=start, end=start + timedelta(days=c["days"] - 1))
            case = f"{trip.city} to {trip.destination} {trip.days}d {trip.language}"
            stats, began, plan, error = RunStats(), time.perf_counter(), None, ""
            try:
                plan = await planner.plan(trip, stats)
            except PlanError as e:
                error = str(e)
            path = save_run("runs", case, plan, time.perf_counter() - began, stats, error)
            print(("OK    " if plan else "FAILED"), case, "->", path)


if __name__ == "__main__":
    asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else 5))
