# Sarvam AI Travel Agent

[![tests](https://github.com/ArchXOX/sarvam_travel_agent/actions/workflows/tests.yml/badge.svg)](https://github.com/ArchXOX/sarvam_travel_agent/actions/workflows/tests.yml)

Type or speak a trip and get a timed, day-by-day plan for travel in India, in one of 14 languages: where to stay and
eat, what to see, how to get there and roughly what it costs.

**Built with:** Python, FastAPI, Sarvam AI (`sarvam-105b`, speech to text, text to speech), Google Serper, Open-Meteo,
SQLite, pytest and Bubble.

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
```

## Interesting parts

- **Fair ranking:** a Bayesian average stops a 5.0 from 12 reviews beating a 4.8 from 6,000.
- **Tested scheduling:** automated tests check hundreds of random trips for overlaps, repeats and closed places.
- **Handles bad model replies:** keeps every valid stop and asks again only for the missing ones.
- **Checks train numbers:** flags five-digit numbers that never appeared in the search results.
- **Protects credits:** daily limits per visitor and in total, plus cached searches. Addresses are never stored.

## First results (v3.0)

Five real trips, in Hindi, Tamil, Odia, Urdu and English:

| Finished | Average time | Stops written | Right script | Repeats, overlaps or closed places |
|---|---|---|---|---|
| 5/5 | 12.7 s | 100% | 100% | 0 |

This is a small baseline. The zeros show that the scheduler works, not that every travel fact is right. Next come 30
test trips, tougher checks on fares and train names, and ratings from fluent speakers.

## Run it (Windows)

```
py -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
pytest
uvicorn app.main:app --reload
```

Add your keys to `.env` before the last command, then open http://127.0.0.1:8000/docs.

To save real test runs and compare versions:

```
python -m scripts.record 5
python -m scripts.compare
```

## Where things are

| Path | What it holds |
|---|---|
| `app/search.py` | Google results, weather and city location |
| `app/ranking.py` | Rating, type filters and duplicate removal |
| `app/scheduling.py` | The timetable |
| `app/sarvam.py`, `app/prompts.py` | Calls to Sarvam and its instructions |
| `app/checks.py` | Checks on replies, and scores for finished plans |
| `app/planner.py` | One trip from start to finish |
| `app/store.py` | Daily limits and the run log |
| `scripts/` | Saves test runs and compares versions |
| `tests/` | Automated tests that use no credits |
| `bubble/` | The page code for Bubble |
| `v1-make/` | The original Make.com version |

## Limitations

- Fares and train times come from search snippets, so check them before booking.
- Road times are estimated from straight-line distance, not live traffic.
- The language check looks at the script, so it cannot tell Hindi from Marathi.

[`CHANGELOG.md`](CHANGELOG.md) records the problems found in each version and how they were fixed.
Developed with AI coding assistance.
