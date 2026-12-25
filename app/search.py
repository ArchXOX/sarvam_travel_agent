"""Live data: Serper for Google results, Open-Meteo for weather and locations, OSRM for roads."""
import hashlib
import json
import time
from datetime import date, timedelta
from pathlib import Path

import httpx

from .config import Settings
from .models import Place, RunStats, TripRequest
from .roads import Roads

SERPER = "https://google.serper.dev"


def place_queries(t: TripRequest) -> list[str]:
    d = t.destination
    return [f"best hotels in {d} India", f"best resorts in {d} India",
            f"best restaurants in {d} India", f"famous local food and cafes in {d} India",
            f"top tourist attractions in {d} India", f"viewpoints temples museums activities in {d} India"]


def web_queries(t: TripRequest) -> list[str]:
    d, o = t.destination, t.city
    return [f"{o} to {d} train name number departure time duration fare",
            f"{o} to {d} flight nearest airport duration fare",
            f"{o} to {d} bus and road distance duration fare",
            f"{d} local transport auto taxi bike rental rates",
            f"{d} festivals events weather in {t.start:%B %Y}",
            f"{d} attractions entry fee opening hours closed day"]


def to_place(r: dict) -> Place | None:
    if not r.get("title") or r.get("latitude") is None or r.get("longitude") is None:
        return None
    return Place(title=r["title"], lat=r["latitude"], lon=r["longitude"], type=r.get("type") or "",
                 rating=r.get("rating") or 0, reviews=r.get("ratingCount") or 0,
                 description=r.get("description") or "", address=r.get("address") or "",
                 phone=r.get("phoneNumber") or "", website=r.get("website") or "",
                 image=r.get("thumbnailUrl") or "",
                 hours=r["openingHours"] if isinstance(r.get("openingHours"), dict) else {})


def snippets(results: dict, count: int) -> str:
    return "\n".join(f"- {o.get('title', '')}: {str(o.get('snippet', ''))[:260]}"
                     for o in results.get("organic", [])[:count])


class Search:
    def __init__(self, client: httpx.AsyncClient, settings: Settings):
        self.client, self.settings = client, settings
        self.cache = Path(settings.data_dir) / "cache"

    async def _serper(self, endpoint: str, queries: list[str], stats: RunStats) -> list[dict]:
        """One batched call. Results are cached on disk to save credits."""
        body = [{"q": q, "gl": "in", "hl": "en"} for q in queries]
        name = hashlib.sha256(json.dumps([endpoint, body]).encode()).hexdigest()[:24]
        file = self.cache / f"{name}.json"
        if file.exists() and time.time() - file.stat().st_mtime < self.settings.cache_hours * 3600:
            return json.loads(file.read_text("utf-8"))
        for attempt in range(3):
            try:
                r = await self.client.post(f"{SERPER}/{endpoint}", json=body, timeout=40,
                                           headers={"X-API-KEY": self.settings.serper_api_key})
                r.raise_for_status()
                data = r.json()
                if not isinstance(data, list):
                    raise ValueError("unexpected search reply")
                self.cache.mkdir(parents=True, exist_ok=True)
                file.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
                return data
            except (httpx.HTTPError, ValueError) as e:
                stats.retry(e)
                if attempt == 2:
                    raise
        raise RuntimeError("unreachable")

    async def places(self, trip: TripRequest, stats: RunStats) -> list[list[Place]]:
        groups = await self._serper("maps", place_queries(trip), stats)
        return [[p for r in g.get("places", []) if (p := to_place(r))] for g in groups]

    async def find(self, name: str, destination: str, stats: RunStats) -> list[Place]:
        """Google Maps results for one place that the visitor typed."""
        groups = await self._serper("maps", [f"{name} {destination} India"], stats)
        return [p for r in groups[0].get("places", []) if (p := to_place(r))]

    async def web(self, trip: TripRequest, stats: RunStats) -> list[dict]:
        return await self._serper("search", web_queries(trip), stats)

    async def locate(self, city: str, stats: RunStats) -> Place | None:
        try:
            r = await self.client.get("https://geocoding-api.open-meteo.com/v1/search", timeout=15,
                                      params={"name": city, "count": 5, "countryCode": "IN"})
            r.raise_for_status()
            found = max(r.json().get("results") or [], key=lambda x: x.get("population") or 0, default=None)
            return Place(city, found["latitude"], found["longitude"]) if found else None
        except (httpx.HTTPError, ValueError, KeyError) as e:
            stats.errors.append(f"locate:{type(e).__name__}")
            return None

    async def weather(self, at: Place, trip: TripRequest, stats: RunStats) -> dict | None:
        """A forecast when the trip is close, otherwise last year's actual weather."""
        start, end, past = trip.start, trip.end, (trip.end - date.today()).days > 14
        url = "https://api.open-meteo.com/v1/forecast"
        if past:
            url = "https://archive-api.open-meteo.com/v1/archive"
            while end > date.today() - timedelta(days=7):
                start, end = start - timedelta(days=364), end - timedelta(days=364)
        try:
            r = await self.client.get(url, timeout=15, params={
                "latitude": at.lat, "longitude": at.lon, "start_date": str(start), "end_date": str(end),
                "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum", "timezone": "auto"})
            r.raise_for_status()
            d = r.json()["daily"]
            days = [{"hi": round(h), "lo": round(l), "mm": m or 0} for h, l, m in
                    zip(d["temperature_2m_max"], d["temperature_2m_min"], d["precipitation_sum"])]
            return {"past": past, "days": days}
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
            stats.errors.append(f"weather:{type(e).__name__}")
            return None

    async def roads(self, places: list[Place], stats: RunStats) -> Roads:
        """Driving times between all places, in one request. Saved, because roads rarely change."""
        points = list({(p.lat, p.lon): p for p in places}.values())[:95]  # the service allows 100
        where = ";".join(f"{p.lon:.5f},{p.lat:.5f}" for p in points)
        url = f"{self.settings.routing_url}/table/v1/driving/{where}"
        file = self.cache / f"road_{hashlib.sha256(url.encode()).hexdigest()[:24]}.json"
        try:
            if file.exists():
                data = json.loads(file.read_text("utf-8"))
            else:
                r = await self.client.get(url, params={"annotations": "duration,distance"}, timeout=25,
                                          headers={"User-Agent": "sarvam-travel-agent (student project)"})
                r.raise_for_status()
                data = {k: r.json()[k] for k in ("durations", "distances")}
                size = len(points)
                if any(len(t) != size or any(len(row) != size for row in t) for t in data.values()):
                    raise ValueError("unexpected road table")
                self.cache.mkdir(parents=True, exist_ok=True)
                file.write_text(json.dumps(data), "utf-8")
            return Roads(points, data["durations"], data["distances"])
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
            stats.errors.append(f"roads:{type(e).__name__}")
            return Roads()
