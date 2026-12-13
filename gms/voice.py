"""The app's side of the Ghost's voice: Kokoro speech and Whisper recognition from voice/server.py (``GMS_VOICE_URL``,
default http://127.0.0.1:8198). When it is not running the page stays text-only and says so."""

from __future__ import annotations

import os

import httpx


class Voice:
    def __init__(self) -> None:
        self.url = os.environ.get("GMS_VOICE_URL", "http://127.0.0.1:8198").rstrip("/")
        self.voice = os.environ.get("GMS_VOICE", "bf_emma")
        self.http = httpx.AsyncClient(timeout=httpx.Timeout(60, connect=3))

    async def state(self) -> dict:
        try:
            h = (await self.http.get(f"{self.url}/health", timeout=3)).json()
            return {"ok": True, "tts": h.get("tts"), "asr": h.get("asr")}
        except (httpx.HTTPError, ValueError):
            return {"ok": False, "why": "the voice server (voice/server.py) is not running; text chat only"}

    async def speak(self, text: str) -> bytes | None:
        if not text.strip():
            return None
        try:
            r = await self.http.post(f"{self.url}/v1/audio/speech", json={"input": text, "voice": self.voice})
            return r.content if r.status_code == 200 else None
        except httpx.HTTPError:
            return None

    async def hear(self, samples: bytes) -> str | None:
        try:
            r = await self.http.post(f"{self.url}/v1/transcribe", content=samples,
                                     headers={"Content-Type": "application/octet-stream"})
            return r.json().get("text", "") if r.status_code == 200 else None
        except (httpx.HTTPError, ValueError):
            return None
