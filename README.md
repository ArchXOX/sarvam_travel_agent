# Sarvam AI Travel Agent

[![tests](https://github.com/ArchXOX/sarvam_travel_agent/actions/workflows/tests.yml/badge.svg)](https://github.com/ArchXOX/sarvam_travel_agent/actions/workflows/tests.yml)

Type or speak a trip and get a timed, day-by-day plan for travel in India, in one of 14 languages: where to stay and
eat, what to see, how to get there and roughly what it costs. Then change any part of it: swap or remove a place, plan
a day again, switch to indoor places for rain, or move to another hotel.

**Built with:** Python, FastAPI, Sarvam AI (`sarvam-105b`, speech to text, text to speech), Google Serper, Open-Meteo,
OSRM, SQLite, pytest and Bubble.

> **Status:** the Python backend works and is tested. Hosting it and connecting the Bubble page is in progress.

## Why it is built this way

In an earlier version, the language model planned everything. It arrived in Munnar at 6:15 PM, then scheduled a
zipline for 9:00 AM the same day. So now **code decides and the model writes**: Python picks the places and builds the
timetable, and Sarvam describes it in the traveller's language.

```mermaid
flowchart TD
    A[Bubble page: form or voice] --> B[FastAPI: check request and daily limit]
    B --> C[Search: Google results through Serper]
    C --> D[Rank: ratings weighted by number of reviews]
    D --> E[Schedule: distances, opening hours, meals]
    E --> F[Sarvam writes each day in parallel]
    F --> G{Complete and in the right script?}
    G -- no: ask only for missing stops --> F
    G -- yes --> H[Finished plan]
    H -- change a stop, a day or the hotel --> E
```

## Interesting parts

- **Fair ranking:** a Bayesian average stops a 5.0 from 12 reviews beating a 4.8 from 6,000.
- **Tested scheduling:** automated tests check hundreds of random trips for overlaps, repeats and closed places.
- **Handles bad model replies:** keeps every valid stop and asks again only for the missing ones.
- **Changes only what is needed:** swapping one stop rebuilds that day and rewrites only the affected stops. Places
  are offered only if they are open and fit the timetable.
- **Stores no trips:** the browser keeps the plan in a signed, compressed ticket, so changes work after a restart and
  an edited ticket is refused.
- **Checks train numbers:** flags five-digit numbers that never appeared in the search results.
- **Protects credits:** daily limits per visitor and in total, plus cached searches. Addresses are never stored.

## Evaluation

30 fixed trips cover 14 languages, 1 to 7 days, and short and long distances. Search results are saved and reused, so
every version is judged on the same facts. Code scores each plan, and fluent speakers rate some without knowing which
version made them. Results are in [`runs/RESULTS.md`](runs/RESULTS.md).

The first five trips scored 100%, but reading the plans showed mistakes those checks missed: one viewpoint visited
twice under two spellings, a flight and a train added into the same total, and breakfast almost two hours from the
hotel. The scores now look for these.

## Run it (Windows)

```
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
pytest
uvicorn app.main:app --reload
```

Add your keys to `.env` before the last command, then open http://127.0.0.1:8000 for the page, or
http://127.0.0.1:8000/docs for the API.

To save real test runs and compare versions:

```
python -m scripts.record 5     # the first 5 trips; leave out the number for all 30
python -m scripts.compare      # compare versions
python -m scripts.sheets       # make pages for people to rate
```

## Where things are

| Path | What it holds |
|---|---|
| `app/search.py` | Google results, weather and city location |
| `app/ranking.py` | Rating, type filters and duplicate removal |
| `app/roads.py` | Driving times between places |
| `app/scheduling.py` | The timetable |
| `app/costs.py` | Adds up the cost of the trip |
| `app/sarvam.py`, `app/prompts.py` | Calls to Sarvam and its instructions |
| `app/checks.py` | Checks on Sarvam's replies |
| `app/scoring.py` | Scores for finished plans |
| `app/planner.py` | One trip from start to finish |
| `app/changes.py` | Changes to a finished plan |
| `app/tickets.py` | The signed copy of a plan that the browser keeps |
| `app/store.py` | Daily limits and the run log |
| `scripts/` | Saves test runs and compares versions |
| `tests/` | Automated tests that use no credits |
| `bubble/` | The page code for Bubble |
| `v1-make/` | The original Make.com version |

## Limitations

- Fares and train times come from search snippets, so check them before booking.
- Driving times come from the free OSRM demo server, without live traffic. A busy app should run its own.
- The language check looks at the script, so it cannot tell Hindi from Marathi.

[`CHANGELOG.md`](CHANGELOG.md) records the problems found in each version and how they were fixed.
Road data © OpenStreetMap contributors. Developed with AI coding assistance.
