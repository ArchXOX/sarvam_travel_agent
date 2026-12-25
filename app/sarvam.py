"""Calls to Sarvam: chat, speech to text and text to speech."""
import httpx

from .config import Settings
from .prompts import system

BASE = "https://api.sarvam.ai"


class Sarvam:
    def __init__(self, client: httpx.AsyncClient, settings: Settings):
        self.client = client
        self.headers = {"api-subscription-key": settings.sarvam_api_key}

    async def write(self, kind: str, language: str, request: str, facts: str) -> str:
        """Returns the reply text. Reasoning is off: in testing it used up the token budget."""
        r = await self.client.post(f"{BASE}/v1/chat/completions", headers=self.headers, timeout=90, json={
            "model": "sarvam-105b",
            "messages": [{"role": "system", "content": system(kind, language)},
                         {"role": "user", "content": f"{request}\n\nFACTS:\n{facts}"}],
            "temperature": 0.3, "max_tokens": 5000, "reasoning_effort": None,
            "response_format": {"type": "json_object"}})
        r.raise_for_status()
        return r.json()["choices"][0]["message"].get("content") or ""

    async def transcribe(self, name: str, audio: bytes, mime: str) -> dict:
        """Speech in any supported Indian language to English text. Nothing is stored."""
        r = await self.client.post(f"{BASE}/speech-to-text", headers=self.headers, timeout=60,
                                   files={"file": (name, audio, mime)}, data={"mode": "translate"})
        r.raise_for_status()
        return {"transcript": r.json().get("transcript") or ""}

    async def speak(self, text: str, code: str) -> dict:
        r = await self.client.post(f"{BASE}/text-to-speech", headers=self.headers, timeout=60, json={
            "text": text, "language_code": code, "model": "bulbul:v3", "speaker": "priya",
            "speech_sample_rate": 16000})
        r.raise_for_status()
        return {"audios": r.json()["audios"]}
