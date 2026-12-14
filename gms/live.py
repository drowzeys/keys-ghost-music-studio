"""Magenta RealTime in the studio (Google DeepMind; weights CC-BY-4.0, code Apache-2.0): offline jams and Live mode,
both with Magenta RealTime 2 (mrt2_small) through the library's JAX path.

Measured on the DGX Spark (12-11/12): mrt2_small 14 ms per 40 ms frame warm (RTF 0.35-0.39, worst 200 ms chunk about
90 ms); mrt3_base 60 ms (RTF 1.5), too slow for live audio-to-audio, whose input path is MLX-only anyway.

Memory (12-12 incident: a jam and Live started at once beside ACE Music and the Studio's brain; MemAvailable fell from
48.6 to 18 GB in 26 s and the guard killed everything). Measured real peaks of one MRT process with a fixed JAX pool
(XLA_PYTHON_CLIENT_MEM_FRACTION=0.16, same speed): 19.7 GiB on the GPU, MemAvailable down 22.9 GiB (29.8 with JAX's
default growing pool). So: one MRT process at a time (``MRTGate``, shared by jams, Live and the tabs), and before it
starts the Studio is asked to unload its brain, cached model pages are dropped, and there must be ``NEED_GIB`` of
memory the GPU can use with the guard's floor still clear; if not, and ACE Music is idle, ACE is paused for the
duration (started again after); otherwise the start is refused with the reason instead of running into an OOM.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import time
import uuid
from pathlib import Path

import httpx

from . import machine
from .tree import TreeError

ROOT = Path(__file__).resolve().parents[1]
MRT_PY = os.environ.get("GMS_MRT_PYTHON", str(ROOT / ".venv-mrt/bin/python"))
MRT_HOME = os.environ.get("GMS_MRT_HOME", os.path.expanduser("~/models/magenta-rt/mrt2"))
MRT_SIZE = os.environ.get("GMS_MRT_SIZE", "mrt2_small")
STUDIO = os.environ.get("STUDIO_URL", "http://127.0.0.1:7870")
# measured drop of available memory for one MRT process: 22.9 GiB through JAX with the fixed pool on the DGX Spark
# (scripts/measure_peak.py); through MLX on an M5 Ultra a jam process peaked at 4.58 GB footprint (2.34 GiB of Metal)
MAC_PEAK_GIB = 4.6
PEAK_GIB = float(os.environ.get("GMS_MRT_PEAK_GIB", MAC_PEAK_GIB if machine.MAC else 22.9))
MRT_BACKEND = os.environ.get("MRT_BACKEND", "mlx" if machine.MAC else "jax")
NEED_GIB = float(os.environ.get("GMS_MRT_NEED_GIB", PEAK_GIB + 3))
GUARD_FLOOR_GIB = machine.guard_floor_gib()
EVICT_DIRS = [d for d in os.environ.get("GMS_EVICT_DIRS", os.path.expanduser("~/models/ming-image-0.2-design")).split(":") if d]
ACE_PAUSE = ROOT / "data" / "ace-paused-by-magenta.json"  # ace_keeper leaves ACE down while this exists
MAGENTA = ROOT / "data" / "magenta"  # jams and live recordings made outside a song
MRT_ENV = {"MRT_HOME": MRT_HOME, "MRT_SIZE": MRT_SIZE, "MRT_BACKEND": MRT_BACKEND, "XLA_PYTHON_CLIENT_PREALLOCATE": "true", "XLA_PYTHON_CLIENT_MEM_FRACTION": "0.16"}
if MRT_BACKEND == "mlx":  # M5 Ultra, mrt2_small, workers/mrt_bench.py (12-14)
    MEASURED = {"rtf": {"mrt2_small": 0.42}, "ms_per_frame": {"mrt2_small": 16.6}, "worst_200ms_chunk_ms": 86,
                "peak_gpu_gib": 2.34, "peak_memavailable_drop_gib": PEAK_GIB, "on": "Apple M5 Ultra, MLX"}
else:  # DGX Spark, JAX
    MEASURED = {"rtf": {"mrt2_small": 0.36, "mrt3_base": 1.5}, "ms_per_frame": {"mrt2_small": 14, "mrt3_base": 60},
                "worst_200ms_chunk_ms": 91, "peak_gpu_gib": 19.7, "peak_memavailable_drop_gib": PEAK_GIB}


class MRTGate:
    """One Magenta RealTime process at a time, admitted only with room for its measured peak."""

    def __init__(self, studio, covers=None) -> None:
        self.studio, self.covers = studio, covers
        self.owner: str | None = None
        self.paused_ace = False
        self.stage: str | None = None

    def state(self) -> dict:
        return {"busy": self.owner is not None, "owner": self.owner, "stage": self.stage, "ace_paused": self.paused_ace,
                "need_gib": NEED_GIB}

    def room(self) -> tuple[bool, str]:
        free, avail = machine.gpu_free_gib(), machine.available_gib()
        ok_gpu = free >= NEED_GIB  # what a new GPU process can get (on GB10 the page cache does not count)
        ok_guard = avail - PEAK_GIB >= GUARD_FLOOR_GIB + 2  # the guard's floor stays clear at the peak
        why = (f"{free:.0f} GB usable by the GPU, {avail:.0f} GB available; Magenta needs {NEED_GIB:.0f} GB "
               f"and must leave the memory guard's {GUARD_FLOOR_GIB:.0f} GB")
        return ok_gpu and ok_guard, why

    async def acquire(self, owner: str) -> None:
        if self.owner:
            raise TreeError(f"Magenta is busy with {self.owner}; one at a time (it needs about {PEAK_GIB:.0f} GB)")
        if self.covers is not None and self.covers.state.get("busy"):
            raise TreeError("Ming-Image is drawing; Magenta waits until the covers are done")
        self.owner = owner
        try:
            self.stage = "making room"
            ok, why = self.room()
            if not ok:
                try:  # the Studio's brain, through the Studio's own route (it reloads it on demand)
                    async with httpx.AsyncClient(timeout=30) as h:
                        await h.post(f"{STUDIO}/api/memory/release", json={"modules": ["bolt"]})
                except httpx.HTTPError:
                    pass
                await asyncio.to_thread(subprocess.run, ["python3", str(ROOT / "scripts/evict_cache.py"), MRT_HOME, *EVICT_DIRS,
                                                         os.environ.get("ACE_MODELS", str(Path.home() / "models/ace-music-v1-flash"))],
                                        capture_output=True, timeout=300)
                await asyncio.sleep(3)
                ok, why = self.room()
            if not ok:
                info = {}
                try:
                    info = await self.studio.ace.info()
                except Exception:  # noqa: BLE001
                    pass
                if info.get("busy") or info.get("queued"):
                    raise TreeError(f"not enough memory for Magenta while ACE Music is making a song ({why}); try again when it is done")
                if info.get("readiness") == "ready":
                    self.stage = "pausing ACE Music to make room"
                    ACE_PAUSE.parent.mkdir(exist_ok=True)
                    ACE_PAUSE.write_text(json.dumps({"by": owner, "at": time.time()}))
                    await asyncio.to_thread(subprocess.run, [str(ROOT / "scripts/ace.sh"), "stop"], capture_output=True, timeout=120)
                    self.paused_ace = True
                    await asyncio.sleep(5)
                    ok, why = self.room()
            if not ok:
                raise TreeError(f"not enough memory for Magenta right now: {why}")
            self.stage = None
        except BaseException:
            await self.release()
            raise

    async def release(self) -> None:
        self.owner, self.stage = None, None
        if self.paused_ace:
            self.paused_ace = False
            ACE_PAUSE.unlink(missing_ok=True)
            await asyncio.to_thread(subprocess.run, [str(ROOT / "scripts/ace.sh"), "start"], capture_output=True, timeout=900)
        ACE_PAUSE.unlink(missing_ok=True)


def to_take_files(src_wav: Path, folder: Path) -> None:
    for args in (["-i", str(src_wav), str(folder / "take.flac")], ["-i", str(src_wav), "-b:a", "256k", str(folder / "take.mp3")]):
        subprocess.run(["ffmpeg", "-v", "error", "-y", *args], capture_output=True, timeout=300)


class Magenta:
    """Jams and live recordings made outside a song: data/magenta/<id>/ with take.mp3, take.flac and item.json."""

    def __init__(self) -> None:
        MAGENTA.mkdir(parents=True, exist_ok=True)

    def folder(self, mid: str) -> Path:
        if not (mid.startswith("m") and mid[1:].isalnum() and len(mid) == 11):
            raise TreeError("no such piece")
        return MAGENTA / mid

    def new(self, kind: str, **fields) -> dict:
        item = {"id": "m" + uuid.uuid4().hex[:10], "kind": kind, "status": "queued", "at": time.time(), **fields}
        self.folder(item["id"]).mkdir(parents=True)
        self.save(item)
        return item

    def save(self, item: dict) -> None:
        (self.folder(item["id"]) / "item.json").write_text(json.dumps(item, indent=1))

    def get(self, mid: str) -> dict:
        path = self.folder(mid) / "item.json"
        if not path.is_file():
            raise TreeError("no such piece")
        return json.loads(path.read_text())

    def list(self) -> list[dict]:
        out = []
        for p in MAGENTA.glob("m*/item.json"):
            try:
                out.append(json.loads(p.read_text()))
            except (OSError, ValueError):
                pass
        return sorted(out, key=lambda x: -x["at"])


class Jams:
    def __init__(self, studio, gate: MRTGate, magenta: Magenta) -> None:
        self.studio, self.gate, self.magenta = studio, gate, magenta

    def available(self) -> dict:
        off = machine.disabled("magenta")
        ok = not off and Path(MRT_PY).is_file() and Path(MRT_HOME, "checkpoints", f"{MRT_SIZE}.safetensors").is_file()
        return {"ok": ok, "model": f"Magenta RealTime ({MRT_SIZE}, {MRT_BACKEND.upper()})", "measured": MEASURED,
                "gate": self.gate.state(), "why": None if ok else off or "Magenta RealTime weights or its environment are missing"}

    def check(self) -> None:
        if not self.available()["ok"]:
            raise TreeError(self.available()["why"])
        if self.gate.owner:
            raise TreeError(f"Magenta is busy with {self.gate.owner}; one at a time")

    async def jam(self, pid: str, prompt: str, seconds: float = 30, audio_from: dict | None = None, weight: float = 0.5,
                  drums: str = "free") -> dict:
        """A jam as a take of a song (change "jam")."""
        self.check()
        tree = self.studio.store.load(pid)
        label = f"Magenta jam: {prompt[:40]}" if prompt else "Magenta jam"
        one = tree.add_options(tree.ghost, [{"label": label, "change": "jam", "why": "Magenta RealTime, offline",
                                             "spec": {"jam": {"prompt": prompt, "seconds": seconds, "audio_from": audio_from,
                                                              "weight": weight, "drums": drums, "model": MRT_SIZE}}}], same_round=True)[0]
        one["status"] = "queued"
        self.studio.save(tree)
        self.studio.spawn(self._run_take(pid, one["id"]))
        return one

    async def jam_alone(self, prompt: str, seconds: float = 30, drums: str = "free") -> dict:
        """A jam in the Magenta tab, not tied to a song."""
        self.check()
        item = self.magenta.new("jam", prompt=prompt, seconds=seconds, drums=drums, model=MRT_SIZE,
                                label=f"Jam: {prompt[:50]}" if prompt else "Jam")
        self.studio.spawn(self._run_alone(item["id"]))
        return item

    def _example(self, pid: str, audio_from: dict | None) -> Path | None:
        if not audio_from:
            return None
        if audio_from.get("upload"):
            f = self.studio.inputs.folder(audio_from["upload"]) / "audio.wav"
            return f if f.is_file() else None
        if audio_from.get("node"):
            folder = self.studio.store.node_folder(pid, audio_from["node"])
            src = folder / "take.flac" if (folder / "take.flac").is_file() else folder / "take.mp3"
            if src.is_file():
                wav = folder / "example.wav"
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-t", "30", str(wav)], capture_output=True, timeout=120)
                return wav
        return None

    async def _render(self, folder: Path, j: dict, example: Path | None) -> dict:
        """Runs the jam worker under the gate; returns its result (raises on failure)."""
        await self.gate.acquire("a jam")
        try:
            self.gate.stage = "jamming"
            args = [MRT_PY, str(ROOT / "workers/mrt_worker.py"), "--size", j.get("model", MRT_SIZE), "--seconds", str(j["seconds"]),
                    "--prompt", j.get("prompt") or "", "--drums", j.get("drums") or "free",
                    "--out", str(folder / "jam.wav"), "--result", str(folder / "jam.json")]
            if example:
                args += ["--audio", str(example), "--audio-weight", str(j.get("weight", 0.5))]
            proc = await asyncio.create_subprocess_exec(*args, stdout=open(folder / "jam.log", "ab"), stderr=subprocess.STDOUT,
                                                        env={**os.environ, **MRT_ENV}, start_new_session=True)
            code = await proc.wait()
            if code != 0 or not (folder / "jam.wav").is_file():
                raise RuntimeError(f"the jam worker ended (code {code}); see jam.log")
            info = json.loads((folder / "jam.json").read_text())
            await asyncio.to_thread(to_take_files, folder / "jam.wav", folder)
            (folder / "jam.wav").unlink(missing_ok=True)
            return info
        finally:
            await self.gate.release()

    async def _run_take(self, pid: str, nid: str) -> None:
        tree = self.studio.store.load(pid)
        one = tree.get(nid)
        j = one["spec"]["jam"]
        folder = self.studio.store.node_folder(pid, nid)
        began = time.time()
        try:
            tree.set(nid, status="running", progress={"stage": "jam"})
            self.studio.save(tree)
            info = await self._render(folder, j, self._example(pid, j.get("audio_from")))
            tree = self.studio.store.load(pid)
            tree.set(nid, status="done", files={"mp3": "take.mp3"}, progress={"audio_end": int(j["seconds"] * 48000)},
                     timings={"total_s": round(time.time() - began, 1), "audio_s": j["seconds"], "load_s": info.get("load_s"),
                              "generate_s": info.get("generate_s"), "realtime": round(1 / info["rtf"], 2) if info.get("rtf") else None},
                     plan={"caption": f"Magenta RealTime ({j['model']}) jam: {j.get('prompt') or ''}", "bpm": "free",
                           "keyscale": "free", "timesignature": "", "duration": j["seconds"]})
            self.studio.save(tree)
        except Exception as error:  # noqa: BLE001
            tree = self.studio.store.load(pid)
            tree.set(nid, status="failed", error=str(error)[:300], progress=None)
            self.studio.save(tree)
        if self.studio.on_take:
            self.studio.on_take(pid, self.studio.store.load(pid).get(nid))

    async def _run_alone(self, mid: str) -> None:
        item = self.magenta.get(mid)
        began = time.time()
        try:
            item.update(status="running")
            self.magenta.save(item)
            info = await self._render(self.magenta.folder(mid), item, None)
            item.update(status="done", file="take.mp3", total_s=round(time.time() - began, 1), load_s=info.get("load_s"),
                        generate_s=info.get("generate_s"), rtf=info.get("rtf"))
        except Exception as error:  # noqa: BLE001
            item.update(status="failed", error=str(error)[:300])
        self.magenta.save(item)


def send_to_song(studio, magenta: Magenta, mid: str, pid: str) -> dict:
    """A Magenta piece (jam or live recording) copied into a song as a take at the Ghost's node."""
    item = magenta.get(mid)
    if item.get("status") != "done":
        raise TreeError("that piece is not finished")
    tree = studio.store.load(pid)
    seconds = float(item.get("seconds") or 0)
    one = tree.add_options(tree.ghost, [{"label": item.get("label") or "Magenta piece", "change": item["kind"],
                                         "why": "from the Magenta tab", "spec": {item["kind"]: {k: item.get(k) for k in
                                                                                                ("prompt", "seconds", "drums", "model")}}}],
                           same_round=True)[0]
    folder = studio.store.node_folder(pid, one["id"])
    for name in ("take.mp3", "take.flac"):
        src = magenta.folder(mid) / name
        if src.is_file():
            (folder / name).write_bytes(src.read_bytes())
    tree.set(one["id"], status="done", files={"mp3": "take.mp3"}, progress={"audio_end": int(seconds * 48000)},
             timings={"audio_s": round(seconds, 1), "total_s": item.get("total_s")},
             plan={"caption": f"Magenta RealTime: {item.get('prompt') or item.get('label')}", "bpm": "free", "keyscale": "free",
                   "timesignature": "", "duration": round(seconds, 1)})
    studio.save(tree)
    return one


class LiveSession:
    """Live mode: one Magenta RealTime 2 engine (workers/mrt_live.py), admitted by the gate. Its 200 ms chunks stream to
    the page (GET /api/live/stream, raw int16 stereo 48 kHz); notes, style and drums come back as control messages; a
    recording can be saved into a song as a take, or kept in the Magenta tab."""

    def __init__(self, studio, gate: MRTGate, magenta: Magenta) -> None:
        self.studio, self.gate, self.magenta = studio, gate, magenta
        self.proc: asyncio.subprocess.Process | None = None
        self.listeners: set[asyncio.Queue] = set()
        self.recording: list[bytes] | None = None
        self.ready = False
        self.started_at = 0.0
        self.last_seen = 0.0
        self.chunks = 0
        self.error: str | None = None
        self.reader: asyncio.Task | None = None

    def state(self) -> dict:
        return {"running": bool(self.proc and self.proc.returncode is None), "ready": self.ready, "error": self.error,
                "starting": self.gate.owner == "Live mode" and not self.ready, "stage": self.gate.stage,
                "recording": self.recording is not None, "chunks": self.chunks,
                "recorded_s": round(sum(len(c) for c in self.recording) / (48000 * 4), 1) if self.recording else 0,
                "model": "Magenta RealTime 2 (mrt2_small)", "chunk_ms": 200, "measured": MEASURED, "gate": self.gate.state()}

    async def start(self) -> dict:
        if self.proc and self.proc.returncode is None:
            return self.state()
        if not Path(MRT_PY).is_file():
            raise TreeError("the Magenta RealTime environment is missing")
        self.error = None
        await self.gate.acquire("Live mode")  # raises with the reason when there is no room or a jam is running
        try:
            self.ready, self.chunks = False, 0
            self.proc = await asyncio.create_subprocess_exec(MRT_PY, str(ROOT / "workers/mrt_live.py"), stdin=asyncio.subprocess.PIPE,
                                                             stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                                                             env={**os.environ, **MRT_ENV}, limit=1 << 20)
        except BaseException:
            await self.gate.release()
            raise
        self.started_at = self.last_seen = time.monotonic()
        loop = asyncio.get_running_loop()
        self.reader = loop.create_task(self._read())
        loop.create_task(self._watch_stderr())
        loop.create_task(self._idle())
        loop.create_task(self._reap())
        return self.state()

    async def _reap(self) -> None:
        """The gate is given back whenever the engine ends (stopped, idle, crashed or killed by the guard)."""
        proc = self.proc
        if proc is None:
            return
        code = await proc.wait()
        if code not in (0, None) and not self.error:
            self.error = f"the Live engine ended (code {code}); see data/logs/live.log"
        if self.gate.owner == "Live mode":
            await self.gate.release()

    async def _watch_stderr(self) -> None:
        assert self.proc and self.proc.stderr
        log = open(ROOT / "data" / "logs" / "live.log", "ab")
        async for line in self.proc.stderr:
            log.write(line)
            log.flush()
            if b'"ready": true' in line:
                self.ready = True

    async def _read(self) -> None:
        assert self.proc and self.proc.stdout
        try:
            while True:
                head = await self.proc.stdout.readexactly(4)
                n = int.from_bytes(head, "little")
                pcm = await self.proc.stdout.readexactly(n)
                self.chunks += 1
                if self.recording is not None:
                    self.recording.append(pcm)
                for q in list(self.listeners):
                    if q.qsize() < 50:
                        q.put_nowait(pcm)
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            self.ready = False
            for q in list(self.listeners):
                q.put_nowait(b"")

    async def _idle(self) -> None:
        while self.proc and self.proc.returncode is None:
            await asyncio.sleep(10)
            if not self.listeners and time.monotonic() - self.last_seen > 120:
                await self.stop()

    async def control(self, msg: dict) -> None:
        if not (self.proc and self.proc.returncode is None and self.proc.stdin):
            raise TreeError("Live mode is not running")
        self.last_seen = time.monotonic()
        self.proc.stdin.write((json.dumps(msg) + "\n").encode())
        await self.proc.stdin.drain()

    async def stop(self) -> None:
        if self.proc and self.proc.returncode is None:
            try:
                await self.control({"type": "quit"})
                await asyncio.wait_for(self.proc.wait(), 10)
            except Exception:  # noqa: BLE001
                self.proc.kill()
        self.proc, self.ready = None, False
        if self.gate.owner == "Live mode":
            await self.gate.release()

    def record(self, on: bool) -> None:
        self.recording = [] if on else self.recording

    def _take_pcm(self) -> tuple[bytes, float]:
        if not self.recording:
            raise TreeError("nothing recorded yet")
        pcm, self.recording = b"".join(self.recording), None
        return pcm, len(pcm) / (48000 * 4)

    async def save(self, pid: str | None, label: str = "") -> dict:
        """Into a song as a take (``pid``), or into the Magenta tab (no ``pid``)."""
        pcm, seconds = self._take_pcm()
        label = label or f"Live take ({seconds:.0f} s)"
        if not pid:
            item = self.magenta.new("live", label=label, seconds=round(seconds, 1), model=MRT_SIZE)
            folder = self.magenta.folder(item["id"])
        else:
            tree = self.studio.store.load(pid)
            one = tree.add_options(tree.ghost, [{"label": label, "change": "live", "why": "played live with Magenta RealTime 2",
                                                 "spec": {"live": {"seconds": seconds}}}], same_round=True)[0]
            folder = self.studio.store.node_folder(pid, one["id"])
        raw = folder / "live.s16"
        raw.write_bytes(pcm)
        wav = folder / "live.wav"
        await asyncio.to_thread(subprocess.run, ["ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", "48000", "-ac", "2", "-i",
                                                 str(raw), str(wav)], capture_output=True, timeout=300)
        await asyncio.to_thread(to_take_files, wav, folder)
        raw.unlink(missing_ok=True)
        wav.unlink(missing_ok=True)
        if not pid:
            item.update(status="done", file="take.mp3")
            self.magenta.save(item)
            return item
        tree = self.studio.store.load(pid)
        tree.set(one["id"], status="done", files={"mp3": "take.mp3"}, progress={"audio_end": int(seconds * 48000)},
                 timings={"audio_s": round(seconds, 1), "total_s": round(seconds, 1)},
                 plan={"caption": "Played live with Magenta RealTime 2 (mrt2_small)", "bpm": "free", "keyscale": "free",
                       "timesignature": "", "duration": round(seconds, 1)})
        self.studio.save(tree)
        return one
