"""A small client for the ACE Music V1 Flash service (``acemusic``, its HTTP API: docs/API.md in that repository).

The service holds the models and keeps its own queue; this app sends it one song per take and follows each song's
events (plan, score, audio windows) until it is done. Audio is fetched as MP3/FLAC when finished and as raw PCM
(float32 stereo, 48 kHz) while it streams.
"""

from __future__ import annotations

import os

import httpx

ACE_URL = os.environ.get("ACE_URL", "http://127.0.0.1:23765")
SONG_FIELDS = ("caption", "lyrics", "duration", "max_duration", "seed", "abc", "score", "bpm", "keyscale", "timesignature",
               "streaming", "sampling", "concurrency", "reference")


class AceError(RuntimeError):
    pass


class Ace:
    def __init__(self, url: str = ACE_URL) -> None:
        self.url = url.rstrip("/")
        self.http = httpx.AsyncClient(base_url=self.url, timeout=httpx.Timeout(60, connect=5))

    async def _json(self, method: str, path: str, body: dict | None = None, timeout: float | None = None):
        try:
            reply = await self.http.request(method, path, json=body if method == "POST" else None,
                                            timeout=timeout or self.http.timeout)
        except httpx.HTTPError as error:
            raise AceError(f"ACE Music is not answering ({type(error).__name__})") from error
        try:
            data = reply.json()
        except ValueError:
            data = {"error": reply.text[:200]}
        if reply.status_code >= 400:
            raise AceError(str(data.get("error") if isinstance(data, dict) else data) or f"HTTP {reply.status_code}")
        return data

    async def info(self) -> dict:
        return await self._json("GET", "/api/info", timeout=5)

    async def ready(self) -> bool:
        try:
            return (await self.info()).get("readiness") == "ready"
        except AceError:
            return False

    async def create(self, song: dict) -> dict:
        body = {k: v for k, v in song.items() if k in SONG_FIELDS and v not in (None, "")}
        if body.get("lyrics") is None:
            body["lyrics"] = ""
        return await self._json("POST", "/api/sessions", body)

    async def retake(self, sid: str, seconds: float, seed: int) -> dict:
        return await self._json("POST", f"/api/sessions/{sid}/retake", {"seconds": float(seconds), "seed": int(seed)})

    async def get(self, sid: str) -> dict:
        return await self._json("GET", f"/api/sessions/{sid}")

    async def events(self, sid: str, since: int = 0) -> dict:
        return await self._json("GET", f"/api/sessions/{sid}/events?since={int(since)}")

    async def stop(self, sid: str) -> dict:
        return await self._json("POST", f"/api/sessions/{sid}/stop", {})

    async def score(self, sid: str) -> dict:
        return await self._json("POST", f"/api/sessions/{sid}/score", {}, timeout=1200)

    async def download(self, sid: str, kind: str, path) -> None:
        async with self.http.stream("GET", f"/api/sessions/{sid}/{kind}", timeout=300) as reply:
            if reply.status_code >= 400:
                raise AceError(f"could not fetch the {kind}: HTTP {reply.status_code}")
            with open(path, "wb") as out:
                async for chunk in reply.aiter_bytes(1 << 16):
                    out.write(chunk)

    async def upload_song(self, path, name: str) -> dict:
        """Adds an audio file to ACE Music's library (POST /api/library/upload); returns its entry (with "id")."""
        from urllib.parse import quote
        try:
            reply = await self.http.post("/api/library/upload", content=open(path, "rb").read(),
                                         headers={"X-Filename": quote(name), "Content-Type": "application/octet-stream"}, timeout=300)
        except httpx.HTTPError as error:
            raise AceError(f"ACE Music is not answering ({type(error).__name__})") from error
        data = reply.json() if reply.content else {}
        if reply.status_code >= 400:
            raise AceError(str(data.get("error") or f"HTTP {reply.status_code}"))
        return data

    async def cover_ready(self) -> bool:
        try:
            return bool((await self._json("GET", "/api/cover", timeout=5)).get("ready"))
        except AceError:
            return False

    async def pcm(self, sid: str, start: int, end: int) -> bytes:
        try:
            reply = await self.http.get(f"/api/sessions/{sid}/pcm", params={"start": int(start), "end": int(end)}, timeout=60)
        except httpx.HTTPError as error:
            raise AceError(f"ACE Music is not answering ({type(error).__name__})") from error
        if reply.status_code >= 400:
            raise AceError(f"pcm: HTTP {reply.status_code}")
        return reply.content
