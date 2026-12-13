"""Ghost Music Studio's voice: the Ghost speaks with Kokoro-82M and hears with Whisper small, both light enough to sit
beside ACE Music on one machine. Adapted from Ghost Machine Studio's voice_agent/kokoro_server.py (MIT, keys Ghost
Machine Studio): the same Kokoro engine and trimming, plus a speech recognizer, in one small server.

    python voice/server.py --port 8198 [--device cpu|cuda] [--voice bf_emma]

POST /v1/audio/speech {"input", "voice"?} -> WAV (24 kHz mono 16-bit)
POST /v1/transcribe   float32 little-endian mono 16 kHz samples -> {"text", "ms"}
GET  /health
Kokoro-82M: hexgrad, Apache-2.0. faster-whisper: SYSTRAN, MIT. Whisper small: OpenAI, MIT.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import threading
import time
import wave

import numpy as np
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response

RATE = 24_000
VOICES = ["bf_emma", "bf_isabella", "af_heart", "af_bella", "am_michael", "bm_george", "bm_fable"]


class Speaker:
    def __init__(self, device: str) -> None:
        import torch
        from kokoro import KModel, KPipeline

        self.lock = threading.Lock()
        km = KModel(repo_id="hexgrad/Kokoro-82M").to(device).eval()
        self.pipes = {lang: KPipeline(lang_code=lang, repo_id="hexgrad/Kokoro-82M", model=km) for lang in "ab"}
        self.torch = torch
        self(" Hello there.", "bf_emma")

    def __call__(self, text: str, voice: str) -> bytes:
        with self.lock, self.torch.inference_mode():
            parts = [r.audio.float().cpu().numpy().reshape(-1) for r in self.pipes[voice[0]](text, voice=voice, speed=1.0)]
        audio = np.concatenate(parts) if parts else np.zeros(RATE // 20, np.float32)
        loud = np.nonzero(np.abs(audio) > 0.005)[0]
        if len(loud):
            audio = audio[max(0, loud[0] - RATE // 50): loud[-1] + RATE * 15 // 100]
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes((np.clip(audio, -1, 1) * 32767).astype(np.int16).tobytes())
        return buf.getvalue()


class Listener:
    def __init__(self, model: str, device: str) -> None:
        from faster_whisper import WhisperModel

        self.lock = threading.Lock()
        self.model = WhisperModel(model, device=device, compute_type="int8" if device == "cpu" else "float16")

    def __call__(self, samples: np.ndarray, language: str | None) -> str:
        with self.lock:
            segments, _ = self.model.transcribe(samples, language=language, beam_size=1, vad_filter=True)
            return " ".join(s.text.strip() for s in segments).strip()


def build(speaker: Speaker, listener: Listener, default_voice: str) -> FastAPI:
    app = FastAPI(title="Ghost Music Studio voice")

    @app.get("/health")
    def health():
        return {"ok": True, "tts": "kokoro-82m", "asr": "whisper-small (faster-whisper)", "voices": VOICES}

    @app.post("/v1/audio/speech")
    async def speech(request: Request):
        body = await request.json()
        text = str(body.get("input", "")).strip()[:800]
        if not text:
            return JSONResponse({"error": "empty input"}, status_code=400)
        voice = body.get("voice") if body.get("voice") in VOICES else default_voice
        wav = await asyncio.get_running_loop().run_in_executor(None, speaker, text, voice)
        return Response(wav, media_type="audio/wav")

    @app.post("/v1/transcribe")
    async def transcribe(request: Request, language: str | None = "en"):
        data = await request.body()
        if len(data) > 16000 * 4 * 90:
            return JSONResponse({"error": "too long"}, status_code=413)
        samples = np.frombuffer(data[: len(data) // 4 * 4], dtype=np.float32)
        t0 = time.monotonic()
        text = await asyncio.get_running_loop().run_in_executor(None, listener, samples, language or None)
        return {"text": text, "ms": round((time.monotonic() - t0) * 1000)}

    return app


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8198)
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--asr-model", default="Systran/faster-whisper-small")
    ap.add_argument("--voice", default="bf_emma")
    a = ap.parse_args()
    uvicorn.run(build(Speaker(a.device), Listener(a.asr_model, "cpu"), a.voice), host="127.0.0.1", port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
