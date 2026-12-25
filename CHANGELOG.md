# What changed and why

## v3.2: change the plan after it is made
- Swap a sight or meal, remove a sight, plan a day again, get a rainy day version, or move to another hotel, with undo.
- Only the affected stops are written again. The other days stay exactly the same, except when the hotel changes.
- A place is offered only if it is open and fits. If a typed place does not fit, the plan stays as it was.
- Plans are not stored on the server. The browser keeps a signed copy and sends it back with each change.
- Changes have their own daily limit, so they do not use up trips.
- The page also opens at the main address of the server, so it can be tried without Bubble.
- New plans get the same timetable as in v3.1: checked on 320 random trips.

## v3.1: fixes from reading and scoring 30 real plans
- Problem: a hill drive of about 30 km was planned as 8.5 km, because distance was guessed from a straight line.
  Fix: real driving times from OSRM, with the old guess only as a fallback.
- Problem: a train and a flight were added into one total. Fix: code adds up the costs, using only the recommended way.
- Problem: flights suggested for short trips, and train numbers with no source. Fix: retried, then removed.
- Problem: one lake visited twice under two spellings. Fix: names are compared without spaces or common words.
- Problem: meals far away and long empty periods. Fix: closer restaurants, and sights shared evenly between days.
- Problem: an evening ceremony planned at 11:40 AM. Fix: such events are only planned for the evening.
- Problem: words mixing two scripts, and meals without a dish. Fix: these stops are written again.
- Long rests count as empty time in the scores, so renaming a gap does not look like an improvement.
- Fares are no longer mistaken for train numbers, so the v3.0 score for that changed slightly.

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
