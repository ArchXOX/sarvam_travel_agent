"""Adds up the cost of a trip in code. The model supplies prices, never totals."""
import re

from .models import Slot, TripRequest

TAXI_PER_KM = 25      # rupees, for the whole vehicle
SHORTEST_RIDE = 60    # rupees
MEAL_PRICE = {"breakfast": 200, "lunch": 350, "dinner": 450}

# travel both ways | stay | food | local transport | entry fees
LABELS = {
    "English": "Travel both ways|Stay|Food|Local transport|Entry fees",
    "Hindi": "आना-जाना|ठहरना|भोजन|स्थानीय परिवहन|प्रवेश शुल्क",
    "Tamil": "போக்குவரத்து (இருவழி)|தங்குமிடம்|உணவு|உள்ளூர் போக்குவரத்து|நுழைவுக் கட்டணம்",
    "Telugu": "రానుపోను ప్రయాణం|బస|భోజనం|స్థానిక రవాణా|ప్రవేశ రుసుము",
    "Kannada": "ಹೋಗಿ ಬರುವ ಪ್ರಯಾಣ|ವಸತಿ|ಊಟ|ಸ್ಥಳೀಯ ಸಾರಿಗೆ|ಪ್ರವೇಶ ಶುಲ್ಕ",
    "Malayalam": "പോക്കുവരവ് യാത്ര|താമസം|ഭക്ഷണം|പ്രാദേശിക ഗതാഗതം|പ്രവേശന ഫീസ്",
    "Bengali": "যাওয়া-আসা|থাকা|খাবার|স্থানীয় যাতায়াত|প্রবেশ মূল্য",
    "Marathi": "जाण्या-येण्याचा प्रवास|राहणे|जेवण|स्थानिक वाहतूक|प्रवेश शुल्क",
    "Gujarati": "આવવા-જવાની મુસાફરી|રોકાણ|ભોજન|સ્થાનિક પરિવહન|પ્રવેશ ફી",
    "Punjabi": "ਆਉਣ-ਜਾਣ ਦਾ ਸਫ਼ਰ|ਠਹਿਰਾਅ|ਭੋਜਨ|ਸਥਾਨਕ ਆਵਾਜਾਈ|ਦਾਖਲਾ ਫੀਸ",
    "Odia": "ଯିବା-ଆସିବା ଯାତ୍ରା|ରହଣି|ଖାଦ୍ୟ|ସ୍ଥାନୀୟ ପରିବହନ|ପ୍ରବେଶ ଶୁଳ୍କ",
    "Assamese": "অহা-যোৱাৰ যাত্ৰা|থকা|খাদ্য|স্থানীয় পৰিবহন|প্ৰৱেশ মাচুল",
    "Urdu": "آنے جانے کا سفر|قیام|کھانا|مقامی آمدورفت|داخلہ فیس",
    "Nepali": "आउने-जाने यात्रा|बसाइ|खाना|स्थानीय यातायात|प्रवेश शुल्क",
}


def amounts(value) -> list[float]:
    """Numbers in a price. Understands 1,200 and digits in Indian scripts."""
    text = re.sub(r"(?<=\d),(?=\d)", "", str(value if value is not None else ""))
    return [float(n) for n in re.findall(r"\d+(?:\.\d+)?", text)]


def typical(value, default: float = 0) -> float:
    """The middle of a range such as ₹400 to ₹600."""
    found = amounts(value)[:2]
    return sum(found) / len(found) if found else default


def total_costs(trip: TripRequest, overview: dict, days: list[dict], schedule: list[list[Slot]]) -> list[dict]:
    """Estimates per person, in rupees."""
    options = overview.get("getting_there") or []
    picked = int(typical(overview.get("recommended_number"), 1))
    option = options[picked - 1] if 1 <= picked <= len(options) else options[0] if options else {}
    travel = 2 * (typical(option.get("fare_number")) or typical(option.get("fare")))
    nights = trip.days - 1
    stay = typical(overview.get("room_price")) * nights / min(2, trip.travellers)
    food = fees = 0.0
    for day in days:
        for s in day["slots"]:
            if s["kind"] in MEAL_PRICE:
                food += typical(s["price"], MEAL_PRICE[s["kind"]])
            elif s["kind"] == "visit":
                fees += (amounts(s["fee"]) or [0])[0]  # the first amount is usually the adult ticket
    rides = [s.leg for slots in schedule for s in slots if s.leg]
    cars = -(-trip.travellers // 4)
    local = sum(max(SHORTEST_RIDE, r.km * TAXI_PER_KM) for r in rides) * cars / trip.travellers
    values = [travel, stay, food, local, fees]
    return [{"item": name, "amount": int(round(v, -1))}
            for i, (name, v) in enumerate(zip(LABELS[trip.language].split("|"), values)) if i != 1 or nights]
