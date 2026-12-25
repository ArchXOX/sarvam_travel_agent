"""Shared data types."""
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, Field, model_validator

MAX_DAYS = 7
Language = Literal["English", "Hindi", "Tamil", "Telugu", "Kannada", "Malayalam", "Bengali",
                   "Marathi", "Gujarati", "Punjabi", "Odia", "Assamese", "Urdu", "Nepali"]


class TripRequest(BaseModel):
    state: str = Field(min_length=2, max_length=60)
    city: str = Field(min_length=2, max_length=60)
    destination: str = Field(min_length=2, max_length=60)
    language: Language = "English"
    start: date
    end: date
    travellers: int = Field(default=2, ge=1, le=20)
    interests: list[str] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def check(self):
        if self.end < self.start:
            raise ValueError("The last day must be on or after the first day.")
        if self.days > MAX_DAYS:
            raise ValueError(f"Trips can be up to {MAX_DAYS} days.")
        if self.city.strip().lower() == self.destination.strip().lower():
            raise ValueError("Start and destination are the same place.")
        return self

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    def date_of(self, index: int) -> date:
        return self.start + timedelta(days=index)


@dataclass
class Place:
    title: str
    lat: float
    lon: float
    type: str = ""
    rating: float = 0.0
    reviews: int = 0
    description: str = ""
    address: str = ""
    phone: str = ""
    website: str = ""
    image: str = ""
    hours: dict = field(default_factory=dict)

    def hours_text(self, day: date) -> str:
        value = self.hours.get(day.strftime("%A"), "")
        return ", ".join(value) if isinstance(value, list) else str(value or "")


@dataclass
class Leg:
    km: float
    minutes: int


@dataclass
class Slot:
    """One stop in a day. start and minutes are in minutes; start counts from midnight."""
    id: int
    kind: str  # arrive, breakfast, visit, lunch, rest, dinner, depart
    place: Place
    start: int
    minutes: int
    leg: Leg | None = None

    @property
    def end(self) -> int:
        return self.start + self.minutes


@dataclass
class RunStats:
    """What happened during one request. Holds no names, addresses or recordings."""
    retries: int = 0
    errors: list[str] = field(default_factory=list)

    def retry(self, error: Exception | str) -> None:
        self.retries += 1
        self.errors.append(error if isinstance(error, str) else type(error).__name__)


class PlanError(Exception):
    """A plan could not be produced. The message is safe to show to the user."""
