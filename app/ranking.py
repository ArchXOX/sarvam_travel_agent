"""Choosing places: a review-weighted rating, type filters and duplicate removal."""
import math
import re

from .models import Place

AVERAGE = 4.2  # rating assumed before there is evidence
WEIGHT = 300   # how many reviews it takes to outweigh that assumption

STAY = re.compile(r"hotel|resort|lodge|guest|\binn\b|homestay|villa|hostel|cottage|farmstay|bed", re.I)
EAT = re.compile(r"restaurant|cafe|coffee|bakery|food|dhaba|sweet|tea house|\bbar\b|diner|eatery", re.I)
NOT_A_SIGHT = re.compile(r"agency|operator|travel|rental|store|estate agent|hospital", re.I)
GENERIC = re.compile(r"hill station|tourist place|places to visit|sightseeing|^i (love|heart)|selfie", re.I)
COMMON = set("the of and in view point park garden temple lake beach india highest top new old sri shri".split())


def norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def score(p: Place) -> float:
    """Bayesian average: 4.9 from 12 reviews should not beat 4.8 from 6,000."""
    return (AVERAGE * WEIGHT + p.rating * p.reviews) / (WEIGHT + p.reviews)


def distance_km(a: Place, b: Place) -> float:
    """Straight-line (haversine) distance."""
    rad = math.radians
    x = math.sin(rad(b.lat - a.lat) / 2) ** 2
    y = math.cos(rad(a.lat)) * math.cos(rad(b.lat)) * math.sin(rad(b.lon - a.lon) / 2) ** 2
    return 12742 * math.asin(math.sqrt(x + y))


def _ranked(places: list[Place], keep) -> list[Place]:
    best: dict[str, Place] = {}
    for p in places:
        if p.title and p.rating and keep(p):
            best.setdefault(norm(p.title) or p.title, p)
    return sorted(best.values(), key=score, reverse=True)


def hotels(places: list[Place]) -> list[Place]:
    return _ranked(places, lambda p: STAY.search(p.type))


def restaurants(places: list[Place]) -> list[Place]:
    return _ranked(places, lambda p: EAT.search(p.type) and not STAY.search(p.type))


def sights(places: list[Place], destination: str) -> list[Place]:
    def keep(p: Place) -> bool:
        return not (NOT_A_SIGHT.search(p.type) or STAY.search(p.type) or EAT.search(p.type)
                    or GENERIC.search(p.title) or p.reviews < 50 or norm(p.title) == norm(destination))
    return drop_duplicates(_ranked(places, keep), destination)


def _same_name(a: str, b: str) -> bool:
    """'fatehsagarpal' and 'fatehsagar' are the same lake."""
    return min(len(a), len(b)) >= 7 and (a in b or b in a)


def drop_duplicates(places: list[Place], destination: str) -> list[Place]:
    """Google often lists one sight twice, e.g. 'Doddabetta Peak' and 'Doddabetta Highest Point'."""
    ignore = COMMON | set(norm(destination).split())

    def words(p: Place) -> set[str]:
        return {w for w in norm(p.title).split() if len(w) > 3 and w not in ignore}

    def core(p: Place) -> str:
        return "".join(w for w in norm(p.title).split() if w not in ignore)

    kept: list[Place] = []
    for p in places:
        same = any(distance_km(p, o) < 0.05 or (distance_km(p, o) < 1.5 and words(p) & words(o))
                   or (distance_km(p, o) < 6 and _same_name(core(p), core(o))) for o in kept)
        if not same:
            kept.append(p)
    return kept
