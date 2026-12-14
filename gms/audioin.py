"""Real audio into ACE Music V1 Flash, with HoppouAI's community models (ACE Music v1 Flash Community License: research,
learning and personal use, not commercial; the YuE2 VAE inside the latent encoder is CC BY-NC 4.0):

1. Sound reference. The Flash Audio Tokenizer turns a recording into Flash's music tokens; 40 seconds of them (the
   loudest stretch) go into the Reference slot of Flash's prompt (a small local patch to ACE Music:
   patches/ace-reference-slot.patch). Measured 12-13: the same vague caption and seed planned "explosive surf rock"
   without it and "nylon guitar, violin, hand percussion" with a fingerpicked folk take as the reference. A hint, not
   a hard control.

2. Continue a recording. ACE Music's retake keeps the start of one of its own songs and writes the rest; the official
   code has no way to start from outside audio. Here a short "context" song is started with the take's caption and the
   wanted length and stopped as soon as its music begins; its checkpoint is then given the recording instead: the
   recording's tokens as the music already written, its encoded latent as what the DiT has rendered, and its audio as the
   committed sound. ACE Music's own retake then continues from the end of the recording. The tokenizer matches Flash's
   own tokens 22.8% of the time and the encoder's latent is soft (R² 0.62, by HoppouAI's measurements), so the join can
   be audible; the continuation is the model's own.

Memory: one worker at a time, measured at 4.5 GiB GPU and MemAvailable -8.8 GiB (tokens + latent of a 60 s song); it
runs beside ACE Music, never beside a Ming batch.
"""

from __future__ import annotations

import asyncio
import json
import os
import random
import subprocess
import time
from pathlib import Path

import numpy as np

from . import machine
from .covers import mem_available_gib
from .tree import TreeError

ROOT = Path(__file__).resolve().parents[1]
ACE_PY = os.environ.get("ACEMUSIC_PYTHON", str(Path.home() / "src/ACE-Music-V1-Flash/.venv/bin/python"))
MODELS = os.environ.get("GMS_ACE_AUDIO_MODELS", str(Path.home() / "models" / "gms-models"))
ACE_OUT = Path(os.environ.get("ACE_OUT", str(ROOT / "data" / "ace")))
NEED_GIB = float(os.environ.get("GMS_ACE_AUDIO_NEED_GIB", 11))  # measured peak 8.8 GiB MemAvailable, 4.5 GiB GPU
GPU_GIB = 6.0  # what the GPU must be able to give (MemFree: the page cache does not count on GB10)
GUARD_GIB = float(os.environ.get("GMS_GUARD_GIB", 20))


def meminfo_available() -> float:
    for line in open("/proc/meminfo"):
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) / 1048576
    return 0.0
RATE, FRAME = 48000, 1920  # 25 frames a second


def loudest_start(wav: Path, seconds: int = 40) -> int:
    """The second where the loudest ``seconds`` of the recording begin (as HoppouAI's reference script picks them)."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(wav), "-ac", "1", "-ar", "1000", "-f", "f32le", "-"],
                         capture_output=True, timeout=120).stdout
    x = np.frombuffer(raw, np.float32)
    whole = len(x) // 1000
    if whole <= seconds:
        return 0
    power = (x[: whole * 1000] ** 2).reshape(whole, 1000).mean(1)
    return int(np.convolve(power, np.ones(seconds), "valid").argmax())


def tokens_text(ids) -> str:
    return "".join(f"<|{int(i):05d}|>" for i in ids)


class AudioIn:
    def __init__(self, studio, covers=None) -> None:
        self.studio, self.covers = studio, covers
        self.lock = asyncio.Lock()
        self.state: dict = {"busy": False, "stage": None}

    def available(self) -> dict:
        need = [Path(MODELS, "flash-audio-tokenizer", "flash-audiotok-v1.safetensors"),
                Path(MODELS, "flash-latent-encoder", "flash-latent-translator-v1.safetensors"),
                Path(MODELS, "yue2-vae", "model.safetensors"), Path(MODELS, "Yue2-WannabeTokenizer", "wannabe_tokenizer")]
        missing = [p.name for p in need if not p.exists()]
        off = machine.disabled("audio_in")
        return {"ok": not missing and not off, "why": off or (f"missing: {', '.join(missing)}" if missing else None), **self.state}

    # ----- the worker: tokens and latent of a recording, cached beside it -----

    async def analyse(self, src: Path, folder: Path, what: str = "both") -> dict:
        """tokens.npy / latent.npy for ``src`` in ``folder`` (cached); returns the worker's result."""
        folder.mkdir(parents=True, exist_ok=True)
        want = {"tokens": ["tokens.npy"], "latent": ["latent.npy"], "both": ["tokens.npy", "latent.npy"]}[what]
        if all((folder / f).is_file() for f in want) and (folder / "result.json").is_file():
            return json.loads((folder / "result.json").read_text())
        if not self.available()["ok"]:
            raise TreeError("the HoppouAI audio models are not downloaded: " + str(self.available()["why"]))
        if self.covers is not None and self.covers.state.get("busy"):
            raise TreeError("Ming-Image is drawing; reading a recording waits until it is done")
        async with self.lock:
            self.state.update(busy=True, stage=f"reading the recording into ACE Music's {what}")
            try:
                # the Studio's brain first, through the Studio's own route (it reloads on demand): with it loaded a new
                # CUDA context failed to start here (12-13, CUDA_ERROR_OUT_OF_MEMORY at 8 GB MemFree)
                try:
                    import httpx
                    async with httpx.AsyncClient(timeout=30) as h:
                        await h.post(os.environ.get("STUDIO_URL", "http://127.0.0.1:7870") + "/api/memory/release", json={"modules": ["bolt"]})
                except Exception:  # noqa: BLE001
                    pass
                for _ in range(24):  # a small job: 4.5 GiB on the GPU (MemFree), 8.8 GiB of MemAvailable at its peak
                    if mem_available_gib() >= GPU_GIB and meminfo_available() - 9 >= GUARD_GIB + 2:
                        break
                    await asyncio.to_thread(subprocess.run, ["python3", str(ROOT / "scripts/evict_cache.py"), MODELS],
                                            capture_output=True, timeout=120)
                    await asyncio.sleep(5)
                else:
                    raise TreeError(f"not enough free memory to read the recording ({mem_available_gib():.0f} GB usable by the GPU, "
                                    f"{meminfo_available():.0f} GB available; it needs {GPU_GIB:.0f} and {NEED_GIB:.0f})")
                env = {**os.environ, "GMS_ACE_AUDIO_MODELS": MODELS, "HF_HOME": str(Path(MODELS) / "hf-home"),
                       "TRANSFORMERS_OFFLINE": "1"}
                proc = await asyncio.create_subprocess_exec(ACE_PY, str(ROOT / "workers/ace_audio.py"), what, str(src), "--out", str(folder),
                                                            stdout=open(folder / "worker.log", "ab"), stderr=subprocess.STDOUT,
                                                            env=env, start_new_session=True)
                code = await proc.wait()
                for wait in (10, 30, 60):  # a CUDA start-up OOM is usually another GPU job starting at that moment (12-14)
                    if code == 0 or "out of memory" not in (folder / "worker.log").read_text(errors="replace")[-4000:].lower():
                        break
                    await asyncio.sleep(wait)
                    await asyncio.to_thread(subprocess.run, ["python3", str(ROOT / "scripts/evict_cache.py"), MODELS], capture_output=True, timeout=120)
                    proc = await asyncio.create_subprocess_exec(ACE_PY, str(ROOT / "workers/ace_audio.py"), what, str(src), "--out", str(folder),
                                                                stdout=open(folder / "worker.log", "ab"), stderr=subprocess.STDOUT,
                                                                env=env, start_new_session=True)
                    code = await proc.wait()
                if code != 0 or not all((folder / f).is_file() for f in want):
                    raise TreeError(f"reading the recording failed (code {code}); see {folder.name}/worker.log")
                await asyncio.to_thread(subprocess.run, ["python3", str(ROOT / "scripts/evict_cache.py"), MODELS], capture_output=True, timeout=120)
                return json.loads((folder / "result.json").read_text())
            finally:
                self.state.update(busy=False, stage=None)

    def source(self, uid: str | None = None, pid: str | None = None, nid: str | None = None) -> tuple[Path, Path, str]:
        """(48 kHz audio, cache folder, a name) of an upload or of a take."""
        if uid:
            info = self.studio.inputs.info(uid)
            folder = self.studio.inputs.folder(uid)
            return folder / "audio.wav", folder / "flash", info["name"]
        folder = self.studio.store.node_folder(pid, nid)
        src = folder / "take.flac" if (folder / "take.flac").is_file() else folder / "take.mp3"
        if not src.is_file():
            raise TreeError("that take is not made yet")
        one = self.studio.store.load(pid).get(nid)
        return src, folder / "flash", f"take {one.get('letter')}"

    async def reference(self, uid: str | None = None, pid: str | None = None, nid: str | None = None) -> str:
        """The recording's 40 loudest seconds as Flash music tokens, for the Reference slot."""
        src, folder, _ = self.source(uid, pid, nid)
        ref = folder / "reference.txt"
        if ref.is_file():
            return ref.read_text()
        await self.analyse(src, folder, "tokens")
        ids = np.load(folder / "tokens.npy")
        start = await asyncio.to_thread(loudest_start, src)
        text = tokens_text(ids[start * 25: start * 25 + 1000])
        ref.write_text(text)
        return text

    # ----- continuing a recording with ACE Music's own retake -----

    async def context_song(self, request: dict) -> str:
        """Starts a song with the continuation's caption and length and stops it once its music begins (its
        checkpoint then holds the prompt, the plan and the DiT condition at the music stage)."""
        song = await self.studio.ace.create({**request, "abc": False, "streaming": True})
        sid, seen = song["id"], 0
        began = time.monotonic()
        stopped = False
        while time.monotonic() - began < 300:
            page = await self.studio.ace.events(sid, seen)
            for e in page.get("events", []):
                seen = e.get("seq", seen)
                if not stopped and e.get("event") == "lm_progress" and e.get("stage") == "music" and (e.get("tokens") or 0) > 0:
                    await self.studio.ace.stop(sid)
                    stopped = True
            if page.get("status") in ("stopped", "complete", "failed", "paused"):
                if page["status"] == "failed":
                    raise TreeError("the context song failed")
                await asyncio.sleep(2)  # the engine's last checkpoint is written before the status
                return sid
            await asyncio.sleep(0.3)
        raise TreeError("the context song did not reach its music in time")

    def inject(self, sid: str, tokens: np.ndarray, latent: np.ndarray, src: Path) -> float:
        """Gives the stopped context song the recording: tokens as the music written so far, the latent as what the DiT
        rendered, the audio as committed. Returns the seconds kept (an even number of frames)."""
        version = ACE_OUT / "versions" / sid
        meta_file = version / "session.json"
        name = json.loads(meta_file.read_text())["checkpoint"]
        if not name or "/" in name:
            raise TreeError("the context song has no checkpoint")
        with np.load(version / name, allow_pickle=False) as c:
            metadata = json.loads(c["metadata"].item())
        state = metadata["state"]
        if state.get("stage") != "music":
            raise TreeError("the context song stopped before its music")
        pcm = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", str(src), "-ac", "2", "-ar", str(RATE), "-f", "f32le", "-"],
                                           capture_output=True, timeout=300, check=True).stdout, dtype="<f4").reshape(-1, 2)
        n = min(len(tokens), len(latent), len(pcm) // FRAME) // 2 * 2
        if n < 50:
            raise TreeError("the recording is too short to continue (at least 2 seconds)")
        first = state["music_id_range"][0]
        state["ids"] = [first + int(t) for t in tokens[:n]]
        state["music_tokens"] = [int(t) for t in tokens[:n]]
        state.pop("lm_complete", None)
        metadata.update(committed=n * FRAME, retake=False, first_pcm=True)
        lat = np.ascontiguousarray(latent[:n], dtype=np.float32)
        tmp = version / (name + ".tmp.npz")
        np.savez(tmp, metadata=json.dumps(metadata, ensure_ascii=False), latent=lat,
                 pending=np.zeros((0, 2), np.float32), first_packet_latent=np.zeros((0, 128), np.float32))
        (version / "audio.f32").write_bytes(np.ascontiguousarray(pcm[: n * FRAME], dtype="<f4").tobytes())
        os.replace(tmp, version / name)
        return n / 25

    async def continue_recording(self, pid: str, *, uid: str | None = None, src_pid: str | None = None,
                                 src_nid: str | None = None, seconds: float = 60, label: str = "") -> dict:
        """A take that is the recording followed by ACE Music's continuation of it (``seconds`` more)."""
        src, folder, name = self.source(uid, src_pid, src_nid)
        tree = self.studio.store.load(pid)
        spec = self.studio.spec_of(tree, tree.ghost)
        spec.pop("retake", None)
        spec["score"] = ""
        spec["continue"] = {"upload": uid, "pid": src_pid, "node": src_nid, "name": name, "seconds": float(seconds)}
        spec["seed"] = random.randint(1, 999_999)
        one = tree.add_options(tree.ghost, [{"label": label or f"Continue {name}", "change": "continue",
                                             "why": "the recording, then ACE Music's continuation of it", "spec": spec}],
                               same_round=True)[0]
        one["status"] = "queued"
        self.studio.save(tree)
        self.studio.spawn(self._run(pid, one["id"], src, folder))
        return one

    async def _run(self, pid: str, nid: str, src: Path, folder: Path) -> None:
        from .service import song_request

        tree = self.studio.store.load(pid)
        one = tree.get(nid)
        spec = one["spec"]
        t0 = time.time()
        try:
            tree.set(nid, status="running", progress={"stage": "reading the recording"})
            self.studio.save(tree)
            got = await self.analyse(src, folder, "both")
            tokens, latent = np.load(folder / "tokens.npy"), np.load(folder / "latent.npy")
            have = min(len(tokens), len(latent)) / 25
            request = song_request(spec)
            request.update(duration=min(600.0, have + float(spec["continue"]["seconds"])), seed=spec["seed"])
            request.pop("score", None)
            if not request.get("reference"):  # the recording itself is the natural sound reference
                start = await asyncio.to_thread(loudest_start, src)
                request["reference"] = tokens_text(tokens[start * 25: start * 25 + 1000])
            tree.set(nid, progress={"stage": "starting the context song"})
            self.studio.save(tree)
            sid = await self.context_song(request)
            kept = await asyncio.to_thread(self.inject, sid, tokens, latent, src)
            song = await self.studio.ace.retake(sid, kept, spec["seed"])
            timings = {"submitted_at": t0, "prepare_s": round(time.time() - t0, 1), "kept_s": kept,
                       "tokens_s": got.get("tokens_s"), "latent_s": got.get("latent_s")}
            tree = self.studio.store.load(pid)
            tree.set(nid, ace=song["id"], status="running", timings=timings, error=None,
                     request={k: (v if k != "reference" else f"{len(v) // 9} tokens") for k, v in (song.get("options") or {}).items() if k != "lyrics"})
            self.studio.save(tree)
            await self.studio._watch(tree, nid)
        except Exception as error:  # noqa: BLE001
            tree = self.studio.store.load(pid)
            tree.set(nid, status="failed", error=str(error)[:400], progress=None)
            self.studio.save(tree)
            if self.studio.on_take:
                self.studio.on_take(pid, tree.get(nid))
