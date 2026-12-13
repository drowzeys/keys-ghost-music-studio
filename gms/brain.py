"""The Ghost's brain: an OpenAI-compatible chat model.

By default it is NVIDIA Nemotron 3.5 Bolt as the local Imagination Studio runs it (its Studio-managed engine): the
Studio is asked for the engine's state (``GET /api/bolt/state``), asked to load it when it is unloaded
(``POST /api/bolt/load``, the Studio's own route, the same one its Brains page uses), and the engine's own address is
then talked to directly. The Studio decides when the engine is unloaded (before a render that needs the memory);
this app never stops or restarts it. ``GMS_BRAIN_URL`` (+ ``GMS_BRAIN_MODEL``) names any other OpenAI-compatible
server instead, and ``GMS_BRAIN=off`` runs without a model: the Ghost then guides with its plain built-in lines.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import time

import httpx

STUDIO = os.environ.get("STUDIO_URL", "http://127.0.0.1:7870")


class Brain:
    def __init__(self) -> None:
        self.mode = os.environ.get("GMS_BRAIN", "studio-bolt")
        self.url = os.environ.get("GMS_BRAIN_URL", "").rstrip("/")
        self.model = os.environ.get("GMS_BRAIN_MODEL", "")
        if self.url:
            self.mode = "url"
        self.http = httpx.AsyncClient(timeout=httpx.Timeout(180, connect=5))
        self.label = {"url": f"{self.model or 'model'} at {self.url}", "off": "built-in lines (no model)"}.get(
            self.mode, "NVIDIA Nemotron 3.5 Bolt (the Imagination Studio's engine)")
        self.last_error: str | None = None
        self.loading_since: float | None = None
        self.lock = asyncio.Lock()
        self.failed_at = 0.0  # when the engine last failed to load: not asked again for RETRY_S
        self.RETRY_S = float(os.environ.get("GMS_BRAIN_RETRY_S", 300))

    async def state(self) -> dict:
        if self.mode == "off":
            return {"ok": False, "label": self.label, "state": "off"}
        if self.mode == "url":
            return {"ok": True, "label": self.label, "state": "external"}
        try:
            s = (await self.http.get(f"{STUDIO}/api/bolt/state", timeout=5)).json()
        except (httpx.HTTPError, ValueError) as error:
            return {"ok": False, "label": self.label, "state": "studio unreachable", "error": str(error)[:120]}
        return {"ok": bool(s.get("loaded")), "label": self.label, "state": s.get("state"), "base": s.get("base"),
                "model": s.get("model"), "error": s.get("error"), "why": s.get("why")}

    async def endpoint(self, wait_s: float = 240) -> tuple[str, str] | None:
        """(base url, model) of a loaded engine, loading the Studio's engine when it is unloaded; None when it cannot."""
        if self.mode == "off":
            return None
        if self.mode == "url":
            return self.url, self.model
        if time.monotonic() - self.failed_at < self.RETRY_S:
            return None
        async with self.lock:
            began = time.monotonic()
            asked = False
            while time.monotonic() - began < wait_s:
                s = await self.state()
                if s.get("ok") and s.get("base"):
                    self.loading_since = None
                    base = s["base"].rstrip("/")
                    return (base if base.endswith("/v1") else base + "/v1"), s.get("model") or "nvidia-nemotron-3.5-bolt"
                if asked and s.get("state") in ("unloaded", "failed") and s.get("error") and time.monotonic() - self.loading_since > 3:
                    self.last_error = f"the Studio's brain failed to load: {str(s.get('error'))[:200]}"
                    self.failed_at = time.monotonic()
                    return None
                if s.get("state") in ("unloaded", None, "failed") and not asked:
                    try:
                        r = await self.http.post(f"{STUDIO}/api/bolt/load", json={}, timeout=15)
                        asked = True
                        self.loading_since = time.monotonic()
                        if r.status_code >= 400:
                            self.last_error = f"the Studio would not load its brain: {r.text[:160]}"
                            return None
                    except httpx.HTTPError as error:
                        self.last_error = f"the Studio is not answering: {error}"
                        return None
                await asyncio.sleep(2)
            self.last_error = "the brain took too long to load"
            self.failed_at = time.monotonic()
            return None

    async def complete(self, messages: list[dict], max_tokens: int = 700, temperature: float = 0.8,
                       json_mode: bool = False) -> str:
        at = await self.endpoint()
        if at is None:
            return ""
        base, model = at
        body = {"model": model, "messages": messages, "max_tokens": max_tokens, "temperature": temperature,
                "chat_template_kwargs": {"enable_thinking": False}}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        try:
            r = await self.http.post(f"{base}/chat/completions", json=body)
            r.raise_for_status()
            text = r.json()["choices"][0]["message"]["content"] or ""
        except (httpx.HTTPError, KeyError, ValueError, IndexError) as error:
            self.last_error = f"brain: {type(error).__name__}: {str(error)[:160]}"
            return ""
        self.last_error = None
        return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()

    async def ask_json(self, system: str, prompt: str, max_tokens: int = 900, temperature: float = 0.8):
        said = await self.complete([{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                                   max_tokens=max_tokens, temperature=temperature, json_mode=True)
        return parse_json(said)


def parse_json(said: str):
    said = re.sub(r"<think>.*?</think>", "", said or "", flags=re.S)
    said = re.sub(r"^```(?:json)?|```$", "", said.strip(), flags=re.M)
    found = re.search(r"[\{\[].*[\}\]]", said, re.S)
    if not found:
        return None
    try:
        return json.loads(found.group(0))
    except ValueError:
        return None
