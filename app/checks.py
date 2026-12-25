"""Checks on model replies, and the scores used to compare versions."""
import json
import re

RANGES = {"Hindi": "\u0900-\u097F", "Marathi": "\u0900-\u097F", "Nepali": "\u0900-\u097F",
          "Tamil": "\u0B80-\u0BFF", "Telugu": "\u0C00-\u0C7F", "Kannada": "\u0C80-\u0CFF",
          "Malayalam": "\u0D00-\u0D7F", "Bengali": "\u0980-\u09FF", "Assamese": "\u0980-\u09FF",
          "Gujarati": "\u0A80-\u0AFF", "Punjabi": "\u0A00-\u0A7F", "Odia": "\u0B00-\u0B7F",
          "Urdu": "\u0600-\u06FF"}
TRAIN_NUMBER = re.compile(r"(?<![\d,₹])\b\d{5}\b(?!,)")


def all_text(value) -> str:
    """Every string inside nested lists and dicts, joined."""
    if isinstance(value, dict):
        return " ".join(all_text(v) for v in value.values())
    if isinstance(value, list):
        return " ".join(all_text(v) for v in value)
    return value if isinstance(value, str) else ""


def script_share(value, language: str) -> float:
    """Share of letters in the right script. English names in brackets are ignored.

    This checks the script, not the language: it cannot tell Hindi from Marathi.
    """
    text = re.sub(r"\([^)]*\)", "", all_text(value))
    latin = len(re.findall(r"[A-Za-z]", text))
    if language == "English":
        other = len(re.findall(r"[\u0600-\u0DFF]", text))
        return latin / (latin + other) if latin + other else 0.0
    native = len(re.findall(f"[{RANGES[language]}]", text))
    return native / (native + latin) if native + latin else 0.0


def in_language(value, language: str) -> bool:
    return script_share(value, language) > 0.5


def read_items(content: str) -> list[dict]:
    """Every complete item in a reply, even when the reply was cut off."""
    items = []
    for text in re.findall(r'\{[^{}]*"id"[^{}]*\}', content):
        try:
            items.append(json.loads(text))
        except json.JSONDecodeError:
            pass
    return items


def read_field(content: str, name: str) -> str:
    match = re.search(rf'"{name}"\s*:\s*("(?:[^"\\]|\\.)*")', content)
    try:
        return json.loads(match.group(1)) if match else ""
    except json.JSONDecodeError:
        return ""


def valid_item(item: dict, language: str) -> bool:
    activity = item.get("activity")
    return (isinstance(activity, str) and bool(item.get("name")) and 0 < len(activity) < 900
            and in_language(activity, language))


def unsupported_train_numbers(value, facts: str) -> list[str]:
    """Five-digit numbers in the plan that never appeared in the search results."""
    return sorted(set(TRAIN_NUMBER.findall(all_text(value))) - set(re.findall(r"\d{5}", facts)))


def score_plan(plan: dict) -> dict:
    """Scores computed by code, stored with every saved run."""
    language = plan["q"]["lang"]
    slots = [s for d in plan["days"] for s in d["slots"]]
    visits = [s["en"] for s in slots if s["kind"] == "visit"]
    overlaps = 0
    for d in plan["days"]:
        for a, b in zip(d["slots"], d["slots"][1:]):
            travel = b["leg"]["min"] if b["leg"] else 0
            overlaps += b["start"] < a["start"] + a["dur"] + travel
    texts = [s["activity"] for s in slots if s["written"]]
    return {
        "stops": len(slots),
        "stops_written_pct": round(100 * sum(s["written"] for s in slots) / len(slots), 1),
        "in_language_pct": round(100 * sum(in_language(t, language) for t in texts) / max(len(texts), 1), 1),
        "avg_activity_chars": round(sum(map(len, texts)) / max(len(texts), 1)),
        "repeated_sights": len(visits) - len(set(visits)),
        "overlaps": overlaps,
        "visits_outside_hours": sum(not s["open"] for s in slots if s["kind"] == "visit"),
        "unsupported_train_numbers": len(plan["warnings"]["train_numbers"]),
    }
