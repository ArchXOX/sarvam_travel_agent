"""The web API, and the page itself at the main address."""
import json
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from .changes import Change, Editor, Look
from .config import VERSION, get_settings
from .models import PlanError, RunStats, TripRequest
from .planner import Planner
from .sarvam import Sarvam
from .search import Search
from .store import LimitReached, Store

log = logging.getLogger("uvicorn.error")
MAX_AUDIO = 5_000_000
PAGE = Path(__file__).parent.parent / "bubble" / "travel_agent_v3_bubble_code.html"


class Speech(BaseModel):
    text: str = Field(min_length=1, max_length=1200)
    code: str = Field(pattern=r"^(en|hi|ta|te|kn|ml|bn|mr|gu|pa|od)-IN$")


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    missing = [n for n in ("serper_api_key", "sarvam_api_key", "visitor_salt") if not getattr(s, n)]
    if missing:
        raise RuntimeError("Add these to your .env file: " + ", ".join(missing).upper())
    async with httpx.AsyncClient() as client:
        app.state.sarvam = Sarvam(client, s)
        app.state.planner = Planner(Search(client, s), app.state.sarvam, s.visitor_salt)
        app.state.store = Store(s.data_dir, s.visitor_salt)
        yield


app = FastAPI(title="Multilingual India travel agent", version=VERSION, lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_methods=["GET", "POST"], allow_headers=["Content-Type"],
                   allow_origins=[o.strip() for o in get_settings().allowed_origins.split(",") if o.strip()])


def address(request: Request) -> str:
    """The visitor's address. Only entries added by our own proxies are trusted."""
    hops = get_settings().proxy_hops
    chain = [x.strip() for x in request.headers.get("x-forwarded-for", "").split(",") if x.strip()]
    if hops and len(chain) >= hops:
        return chain[-hops]
    return request.client.host if request.client else "unknown"


def take(request: Request, kind: str) -> None:
    s = get_settings()
    limits = {"trip": (s.trips_per_visitor, s.trips_per_day), "change": (s.changes_per_visitor, s.changes_per_day),
              "look": (s.looks_per_visitor, s.looks_per_day), "voice": (s.voice_per_visitor, s.voice_per_day)}
    try:
        request.app.state.store.take(address(request), kind, *limits[kind])
    except LimitReached as e:
        raise HTTPException(429, str(e)) from e


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def page():
    """The same page as in Bubble, talking to this server."""
    code = PAGE.read_text("utf-8").replace("https://YOUR-APP.onrender.com", "")
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Travel agent</title>'
            '<meta name="viewport" content="width=device-width, initial-scale=1"></head>'
            f'<body style="margin:0">{code}</body></html>')


@app.get("/health")
def health():
    return {"ok": True, "version": VERSION}


@app.get("/my-address")
def my_address(request: Request):
    """Shows a visitor the address used for their own limit. Use it to set PROXY_HOPS."""
    return {"address": address(request)}


@app.post("/plan")
async def plan(trip: TripRequest, request: Request):
    take(request, "trip")
    state, stats, started, ok = request.app.state, RunStats(), time.perf_counter(), False
    try:
        result = await state.planner.plan(trip, stats)
        ok = True
        return result
    except PlanError as e:
        raise HTTPException(502, str(e)) from e
    finally:
        if not ok:
            state.store.give_back(address(request), "trip")
        row = state.store.log(VERSION, trip, ok, round((time.perf_counter() - started) * 1000), stats)
        log.info("trip %s", json.dumps(row, ensure_ascii=False))


@app.post("/options")
async def options(look: Look, request: Request):
    """Places that could replace one stop. Uses no Sarvam calls."""
    take(request, "look")
    try:
        return {"options": await Editor(request.app.state.planner).options(look, RunStats())}
    except PlanError as e:
        raise HTTPException(409, str(e)) from e


@app.post("/change")
async def change(body: Change, request: Request):
    """Changes a stop, a day or the hotel, and returns the whole updated plan."""
    take(request, "change")
    stats, started, ok = RunStats(), time.perf_counter(), False
    try:
        result = await Editor(request.app.state.planner).apply(body, stats)
        ok = True
        return result
    except PlanError as e:
        raise HTTPException(409, str(e)) from e
    finally:
        if not ok:
            request.app.state.store.give_back(address(request), "change")
        log.info("change %s", json.dumps({"action": body.action, "ok": ok, "retries": stats.retries,
                                          "ms": round((time.perf_counter() - started) * 1000)}))


@app.post("/transcribe")
async def transcribe(request: Request, file: UploadFile = File()):
    audio = await file.read(MAX_AUDIO + 1)
    if not audio or len(audio) > MAX_AUDIO:
        raise HTTPException(413, "The recording is empty or too long.")
    take(request, "voice")
    try:
        return await request.app.state.sarvam.transcribe(file.filename or "voice.webm", audio,
                                                         file.content_type or "audio/webm")
    except (httpx.HTTPError, ValueError) as e:
        raise HTTPException(502, "The recording could not be understood. Please try again.") from e


@app.post("/speak")
async def speak(body: Speech, request: Request):
    take(request, "voice")
    try:
        return await request.app.state.sarvam.speak(body.text, body.code)
    except (httpx.HTTPError, ValueError, KeyError) as e:
        raise HTTPException(502, "Audio is not available right now.") from e
