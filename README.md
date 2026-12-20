# Sarvam AI Travel Agent (v0.1 — In Progress)

> **Status:** Active development (MVP working end-to-end). Currently showcasing the v0.1 Bubble + Make.com orchestration while iterating toward stronger evaluation, structured outputs, and a Python backend migration.

Multilingual AI travel agent that generates a 3-day travel itinerary based on the **origin state, budget tier, and preferred language**. It pairs live web search (**Google Serper API**) with **Sarvam AI (`sarvam-105b`)** to generate tailored itineraries with transport options, hotel stays, and local food recommendations.

---

## Architecture (v0.1)

```text
[Bubble Frontend]
   │  (origin, budget tier, language)
   ▼
[Make.com Webhook]
   │
   ├──► [Google Serper API] ──► Live web search snippets
   │                                │
   │                                ▼ (sanitized via escapeJSON())
   └──► [Sarvam AI API: sarvam-105b] ──► Structured itinerary generation
   │
   ▼
[Bubble API Connector] ──► UI rendering
