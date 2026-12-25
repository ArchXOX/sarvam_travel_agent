"""Road distance and driving time between places.

Real figures come from OSRM (OpenStreetMap roads). When there are none, an estimate is used.
"""
import math

from .models import Leg, Place
from .ranking import distance_km

SLOWER = 1.25  # OSRM assumes clear roads; allow for traffic, parking and hill bends


def estimate(a: Place, b: Place) -> Leg:
    """Straight line x 1.5 at 22 km/h. Too short in the hills, so only a fallback."""
    km = distance_km(a, b) * 1.5
    return Leg(km=max(0.5, round(km * 2) / 2), minutes=max(10, math.ceil(km / 22 * 12) * 5))


class Roads:
    def __init__(self, places: list[Place] = (), seconds=None, metres=None):
        self.index = {(p.lat, p.lon): i for i, p in enumerate(places)}
        self.seconds, self.metres = seconds or [], metres or []

    def leg(self, a: Place, b: Place) -> Leg:
        i, j = self.index.get((a.lat, a.lon)), self.index.get((b.lat, b.lon))
        if self.seconds and i is not None and j is not None:
            s, m = self.seconds[i][j], self.metres[i][j]
            if s is not None and m is not None:
                return Leg(km=max(0.5, round(m / 500) / 2), minutes=max(10, math.ceil(s * SLOWER / 300) * 5))
        return estimate(a, b)
