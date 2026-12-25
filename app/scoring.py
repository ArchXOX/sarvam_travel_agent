"""Scores for a finished plan, computed by code. Lower is better unless the name says otherwise.

These find likely problems. They do not prove that a plan is correct, so people rate plans too.
"""
import re

from .checks import all_text, in_language, unsupported_train_numbers

# The words for train and flight as they are usually written in each language.
TRAIN = re.compile("train|ट्रेन|रेल|ரயில்|రైలు|ట్రైన్|ರೈಲು|ട്രെയിൻ|ট্রেন|ৰে'ল|ৰেল|ট্ৰেইন|ટ્રેન|ਰੇਲ|ਟ੍ਰੇਨ|ଟ୍ରେନ|ٹرین", re.I)
FLIGHT = re.compile("flight|फ्लाइट|फ़्लाइट|विमान|उड़ान|उडान|விமான|ఫ్లైట్|విమాన|ಫ್ಲೈಟ್|ವಿಮಾನ|ഫ്ലൈറ്റ്|വിമാന|"
                    "ফ্লাইট|বিমান|ফ্লাইট|ફ્લાઇટ|વિમાન|ਫਲਾਈਟ|ਉਡਾਣ|ଫ୍ଲାଇଟ|ବିମାନ|فلائٹ|پرواز", re.I)
NOT_NAMES = {"veg", "non", "nonveg", "vegetarian", "the", "and", "approx", "approximately"}
FAR_MEAL = 40    # minutes of travel for a meal
IDLE = 90        # minutes with nothing planned
LONG_REST = 150
SHORT_TRIP = 200  # km; below this a flight makes little sense


def _compact(title: str) -> str:
    return re.sub(r"[^a-z0-9]", "", title.lower())


def repeated_sights(titles: list[str]) -> int:
    """Counts the same sight under slightly different spellings, e.g. 'Viewpoint' and 'View point'."""
    seen, repeats = [], 0
    for title in map(_compact, titles):
        if any(title == s or (min(len(title), len(s)) > 11 and (title in s or s in title)) for s in seen):
            repeats += 1
        else:
            seen.append(title)
    return repeats


def cost_problems(plan: dict) -> int:
    """Both a train and a flight added into one total, or a hotel charged on a one-day trip."""
    costs = [c for c in plan["o"].get("costs") or [] if isinstance(c, dict)]
    items = [str(c.get("item", "")) for c in costs]
    problems = int(any(TRAIN.search(i) for i in items) and any(FLIGHT.search(i) for i in items))
    if plan["q"]["n"] == 1 and len(costs) == 5:  # the prompt asks for stay as the second item
        amount = re.sub(r"[^\d.]", "", str(costs[1].get("amount", "")))
        problems += bool(amount) and float(amount) > 0
    return problems


def unsupported_names(plan: dict, facts: str) -> list[str]:
    """English names in brackets whose words mostly never appeared in the search results."""
    known = f"{facts} {plan['q']['city']} {plan['q']['state']} {plan['q']['dest']}".lower()
    known += " " + " ".join(s["en"] for d in plan["days"] for s in d["slots"]).lower()
    found = set()
    for name in re.findall(r"\(([A-Za-z][^()]{3,70})\)", all_text([plan["o"], plan["days"]])):
        words = [w for w in re.findall(r"[a-z]{3,}", name.lower()) if w not in NOT_NAMES]
        if words and sum(w in known for w in words) < len(words) / 2:
            found.add(name)
    return sorted(found)


def score_plan(plan: dict, facts: str | None = None) -> dict:
    language = plan["q"]["lang"]
    slots = [s for d in plan["days"] for s in d["slots"]]
    visits = [s for s in slots if s["kind"] == "visit"]
    overlaps = gaps = 0
    for d in plan["days"]:
        for a, b in zip(d["slots"], d["slots"][1:]):
            spare = b["start"] - a["start"] - a["dur"] - (b["leg"]["min"] if b["leg"] else 0)
            overlaps += spare < 0
            gaps += spare > IDLE
        # Long rests count as empty time too, so relabelling a gap does not improve the score.
        gaps += sum(s["kind"] == "rest" and s["dur"] > LONG_REST for s in d["slots"])
    texts = [s["activity"] for s in slots if s["written"]]
    overview = [t for t in _strings({k: v for k, v in plan["o"].items() if k != "costs"}) if len(t) > 3]
    flights = [g for g in plan["o"].get("getting_there") or [] if FLIGHT.search(all_text([g.get("mode")]))]
    road_km = plan.get("road_km")

    def share(values):
        return round(100 * sum(in_language(t, language) for t in values) / max(len(values), 1), 1)

    return {
        "stops_written_pct": round(100 * len(texts) / len(slots), 1),
        "stops_in_language_pct": share(texts),
        "overview_in_language_pct": share([t for t in overview if re.search(r"[^\W\d_]{3,}", t)]),
        "repeated_sights": repeated_sights([v["en"] for v in visits]),
        "cost_problems": cost_problems(plan),
        "odd_flights": len(flights) if road_km is not None and road_km < SHORT_TRIP else
                       (0 if road_km is not None else None),
        "unsupported_names": len(unsupported_names(plan, facts)) if facts is not None else None,
        "unsupported_trains": len(unsupported_train_numbers([plan["o"], plan["days"]], facts))
                              if facts is not None else None,
        "far_meals": sum(bool(s["leg"]) and s["leg"]["min"] > FAR_MEAL for s in slots
                         if s["kind"] in ("breakfast", "lunch", "dinner")),
        "idle_gaps": gaps,
        "overlaps": overlaps,
        "closed_visits": sum(not v["open"] for v in visits),
    }


def _strings(value) -> list[str]:
    if isinstance(value, dict):
        return [t for v in value.values() for t in _strings(v)]
    if isinstance(value, list):
        return [t for v in value for t in _strings(v)]
    return [value] if isinstance(value, str) else []
