# Itinerary Generation Prompt (`sarvam-105b`)

This prompt is sent to `https://api.sarvam.ai/v1/chat/completions` from Make.com Module 10 after Google Serper returns live search snippets.

## API Payload

```json
{
  "model": "sarvam-105b",
  "messages": [
    {
      "role": "system",
      "content": "You are a direct travel planner. Pick the single best destination from the user's search highlights immediately without comparing alternatives, and output a concise 3-day itinerary (under 500 words)."
    },
    {
      "role": "user",
      "content": "{{escapeJSON(\"Plan a 3-day long-weekend trip starting from \" + 1.origin + \" with a \" + 1.budget + \" budget. Write the ENTIRE response in \" + 1.language + \". Pick ONE destination from these highlights and build the itinerary: \" + 9.data.organic[1].snippet + \" | \" + 9.data.organic[2].snippet + \" | \" + 9.data.organic[3].snippet)}}"
    }
  ],
  "max_tokens": 8000,
  "reasoning_effort": "low"
}
