"""Everything needed to change a plan later, packed into text that the visitor's browser keeps.

Nothing is stored on the server, so changes still work after a restart. The ticket is signed, so an
edited one is refused. It is not encrypted: it holds only the plan and public search results.
"""
import base64
import hashlib
import hmac
import json
import zlib
from dataclasses import asdict

from .models import Leg, Place, PlanError, Slot, TripRequest

FORMAT = 1
MAX_BYTES = 3_000_000
LISTS = ("hotels", "food", "sights")


def _sign(data: bytes, secret: str) -> str:
    return hmac.new(f"ticket|{secret}".encode(), data, hashlib.sha256).hexdigest()


def pack(state: dict, secret: str) -> str:
    places: list[Place] = state["places"]
    number = {id(p): i for i, p in enumerate(places)}
    data = {**state, "format": FORMAT, "trip": state["trip"].model_dump(mode="json"),
            "places": [asdict(p) for p in places],
            **{k: [number[id(p)] for p in state[k]] for k in LISTS},
            "schedule": [[[s.kind, number[id(s.place)], s.start, s.minutes, s.leg and [s.leg.km, s.leg.minutes]]
                          for s in day] for day in state["schedule"]]}
    packed = base64.urlsafe_b64encode(zlib.compress(json.dumps(data, ensure_ascii=False).encode(), 9))
    return f"{packed.decode()}.{_sign(packed, secret)}"


def unpack(ticket: str, secret: str) -> dict:
    packed, _, signature = ticket.partition(".")
    if not hmac.compare_digest(_sign(packed.encode(), secret).encode(), signature.encode()):
        raise PlanError("This plan can no longer be changed. Please plan the trip again.")
    data = json.loads(zlib.decompressobj().decompress(base64.urlsafe_b64decode(packed), MAX_BYTES))
    if data.get("format") != FORMAT:
        raise PlanError("This plan was made by an older version. Please plan the trip again.")
    places = [Place(**p) for p in data["places"]]
    data.update(trip=TripRequest(**data["trip"]), places=places, **{k: [places[i] for i in data[k]] for k in LISTS})
    data["schedule"] = [[Slot(n, kind, places[p], start, minutes, Leg(*leg) if leg else None)
                         for n, (kind, p, start, minutes, leg) in enumerate(day, 1)] for day in data["schedule"]]
    return data
