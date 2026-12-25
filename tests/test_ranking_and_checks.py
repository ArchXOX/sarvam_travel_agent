from app import checks, ranking
from tests.helpers import HINDI, place


def test_many_reviews_beat_a_few_perfect_ones():
    assert ranking.score(place("A", rating=4.8, reviews=6000)) > ranking.score(place("B", rating=5.0, reviews=12))


def test_one_sight_with_two_listings_is_kept_once():
    a = place("Doddabetta Peak", lat=11.400, lon=76.735, reviews=9000)
    b = place("Doddabetta Ooty Highest Point", lat=11.403, lon=76.737)
    c = place("Government Botanical Garden", lat=11.418, lon=76.711)
    titles = {p.title for p in ranking.sights([a, b, c], "Ooty")}
    assert titles == {"Doddabetta Peak", "Government Botanical Garden"}


def test_tour_agencies_and_generic_listings_are_dropped():
    found = [place("Munnar Tours", "Sightseeing tour agency"), place("I Love Munnar"), place("Munnar"),
             place("Tea Museum", "Museum")]
    assert [p.title for p in ranking.sights(found, "Munnar")] == ["Tea Museum"]


def test_language_check():
    assert checks.in_language(HINDI + " (Tea Museum)", "Hindi")
    assert not checks.in_language("Enjoy the tea gardens", "Hindi")
    assert not checks.in_language(HINDI, "Tamil")


def test_reads_whole_items_from_a_cut_off_reply():
    reply = '{"title":"T","items":[{"id":1,"activity":"a"},{"id":2,"activity":"b"},{"id":3,"act'
    assert [i["id"] for i in checks.read_items(reply)] == [1, 2]
    assert checks.read_field(reply, "title") == "T"


def test_flags_only_train_numbers_missing_from_the_facts():
    text = {"how": "Take train 12671 or 99999. Hotel ₹15000, total ₹1,25,000."}
    assert checks.unsupported_train_numbers(text, "12671 Nilgiri Express") == ["99999"]
