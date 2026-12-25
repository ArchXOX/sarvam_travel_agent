# v0.1: the original Bubble + Make.com version

The first working version. It took a starting state, a budget tier and a language, ran one Google search through
Serper, sent three snippets to `sarvam-105b`, and returned a 3-day itinerary as plain text.

- `make-blueprint/`: the Make.com scenario, with API keys replaced by placeholders
- `prompts/`: the prompt it used
- `examples/`: a sample itinerary it produced

See [`CHANGELOG.md`](../CHANGELOG.md) for what was learned and why it was rebuilt in Python.
