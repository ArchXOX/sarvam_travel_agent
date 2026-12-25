"""Checks on model replies. The scores used to compare versions are in scoring.py."""
import json
import re

RANGES = {"Hindi": "\u0900-\u097F", "Marathi": "\u0900-\u097F", "Nepali": "\u0900-\u097F",
          "Tamil": "\u0B80-\u0BFF", "Telugu": "\u0C00-\u0C7F", "Kannada": "\u0C80-\u0CFF",
          "Malayalam": "\u0D00-\u0D7F", "Bengali": "\u0980-\u09FF", "Assamese": "\u0980-\u09FF",
          "Gujarati": "\u0A80-\u0AFF", "Punjabi": "\u0A00-\u0A7F", "Odia": "\u0B00-\u0B7F",
          "Urdu": "\u0600-\u06FF"}
TRAIN_NUMBER = re.compile(r"(?<![\d,.₹])\b\d{5}\b(?![,.]?\d)")
MONEY_FIELDS = {"fare", "fare_number", "amount", "price", "fee", "cost", "costs", "room_price", "day_cost"}
INDIC = "\u0900-\u0963\u0966-\u0DFF"  # Indian scripts, without the full stop that several of them share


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


def clean_script(text: str, language: str) -> bool:
    """False when a word mixes scripts, such as 'ਰਿਸ਼ikesh', or letters of another Indian script appear."""
    text = re.sub(r"\([^)]*\)", "", text)
    if language == "English":
        return not re.search(f"[{INDIC}]", text)
    own = RANGES[language]
    if re.search(f"[{own}][A-Za-z]|[A-Za-z][{own}]", text):
        return False
    foreign = re.sub(f"[{own}]", "", text)
    return language == "Urdu" or not re.search(f"[{INDIC}]", foreign)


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


MEALS = ("breakfast", "lunch", "dinner")


def valid_item(item: dict, language: str, kind: str = "", strict: bool = False) -> bool:
    """strict also asks for clean spelling and complete meals. It is dropped on the last try."""
    activity = item.get("activity")
    if not (isinstance(activity, str) and item.get("name") and 0 < len(activity) < 900
            and in_language(activity, language)):
        return False
    if not strict:
        return True
    complete = kind not in MEALS or (item.get("dish") and item.get("price"))
    return bool(complete) and clean_script(all_text(item), language)


def without_money(value):
    """The same data without price fields, whose numbers can look like train numbers."""
    if isinstance(value, dict):
        return {k: without_money(v) for k, v in value.items() if k not in MONEY_FIELDS}
    return [without_money(v) for v in value] if isinstance(value, list) else value


def unsupported_train_numbers(value, facts: str) -> list[str]:
    """Five-digit numbers in the plan that never appeared in the search results."""
    return sorted(set(TRAIN_NUMBER.findall(all_text(without_money(value)))) - set(re.findall(r"\d{5}", facts)))
