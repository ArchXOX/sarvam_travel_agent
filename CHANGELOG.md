# What changed and why

## Evaluation, second round
- The first scores were all perfect, so they could not show improvement.
- Added 30 test trips and scores for near-identical sights, cost mistakes, far meals, empty gaps, flights on short
  trips and names missing from the search results.
- The planner did not change, so v3.0 is still the baseline.

## v3.0: Python
- Moved search, ranking, scheduling and checks from Make.com and browser JavaScript to FastAPI.
- Handles midday closing (for example, temples open 6 AM-12 PM and 4-8 PM). Before, these counted as open all day.
- If no nearby restaurant is open, the meal is at the hotel. Before, a closed restaurant could be used.
- Added daily limits, a run log, saved test runs and automated tests.
- Flags five-digit train numbers that were not in the search results.

## v2: code builds the timetable
- Problem seen: the model arrived at 6:15 PM on day 1, then planned a 9:00 AM activity. Another day had two lunches.
- Fix: code builds the schedule and the model only writes the descriptions.
- Problem seen: some replies were a placeholder or were cut off.
- Fix: keep every valid stop and ask again only for the missing ones.
- Problem seen: reasoning mode used up the token limit and returned nothing.
- Fix: reasoning turned off.

## v0.1: Make.com (see `v1-make/`)
- One search, three snippets and one model call, returned as plain text.
