"""Cover art for a take, made with Ming-Image-0.2-Design (inclusionAI, MIT): the Ghost proposes two to four concepts
from the song (title, lyrics, style), the person picks which to render (or all), each concept becomes a 1:1 cover
(optionally a 16:9 banner), and the chosen cover is shown in the tree and embedded in the exported MP3/FLAC.

Memory: Ming in BF16 peaked at 50.6 GiB for a 1024 px cover here (its README validates 80 GiB GPUs at 2048 px), more
than is free beside ACE Music and the Ghost's brain on a 128 GB DGX Spark. So a cover batch time-shares the machine: the Studio is asked to unload its brain (its
own route), ACE Music is stopped once its queue is empty (when there is still not enough room), the worker renders
the whole batch in one load, and ACE Music is started again. The worker runs under the app's memory guard.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import time
import uuid
from pathlib import Path

import httpx

from .tree import TreeError
from .writer import SYSTEM, style_line

ROOT = Path(__file__).resolve().parents[1]
MING_MODEL = os.environ.get("GMS_MING_MODEL", os.path.expanduser("~/models/ming-image-0.2-design"))
MING_PY = os.environ.get("GMS_MING_PYTHON", str(ROOT / ".venv-ming/bin/python"))
NEED_GIB = float(os.environ.get("GMS_MING_NEED_GIB", 56))  # measured: 50.6 GiB peak for a 1024 px cover
STUDIO = os.environ.get("STUDIO_URL", "http://127.0.0.1:7870")
PAUSE = ROOT / "data" / "covers-running.json"  # a cover batch in progress (and whether it paused ACE Music)

CONCEPTS = ("Song title: {title}\nIdea: {idea}\nStyle: {style}\nLyrics (excerpt): {lyrics}\n\nPropose {n} clearly different album "
            "cover concepts for this song (different imagery, palette and typography each). Each cover shows the song title "
            "as text. No real people, no logos, no brand names, no existing artwork. Reply as JSON: {{\"concepts\": [{{\"name\": "
            "\"two to four words\", \"title_text\": \"the exact text on the cover (the song title)\", \"visual\": \"two "
            "sentences: the image, its composition and light\", \"palette\": \"a few colours\", \"typography\": \"the "
            "lettering style and where it sits\"}}]}}")


def mem_available_gib() -> float:
    """What a new CUDA process can get on a DGX Spark: MemFree (the GPU's free memory excludes the page cache, so
    MemAvailable overstates it)."""
    for line in open("/proc/meminfo"):
        if line.startswith("MemFree:"):
            return int(line.split()[1]) / 1048576
    return 0.0


def cover_prompt(c: dict, aspect: str = "1:1") -> str:
    text = str(c.get("title_text") or "").strip()[:60]
    shape = "Square album cover artwork" if aspect == "1:1" else "Wide 16:9 banner artwork for a song release"
    return (f"{shape}. {c.get('visual', '')} Colour palette: {c.get('palette', '')}. "
            + (f"Typography: the title '{text}' in {c.get('typography', 'clean modern lettering')}. Render all text exactly "
               "as written. Do not invent additional copy. " if text else "No text. ")
            + "Original artwork: no real people, no logos, no brand names.")


class Covers:
    def __init__(self, studio, brain) -> None:
        self.studio, self.brain = studio, brain
        self.lock = asyncio.Lock()
        self.state: dict = {"busy": False, "stage": None}

    def available(self) -> dict:
        ok = Path(MING_MODEL, "transformer").is_dir() and Path(MING_PY).is_file()
        return {"ok": ok, "model": "Ming-Image-0.2-Design", "why": None if ok else "Ming-Image weights are not downloaded yet",
                **self.state}

    async def propose(self, pid: str, nid: str, n: int = 3, note: str = "") -> list[dict]:
        tree = self.studio.store.load(pid)
        one = tree.get(nid)
        if not one["parent"]:
            raise TreeError("covers belong to a take")
        spec = one["spec"]
        title = spec.get("title") or tree.data["brief"].get("title") or tree.data["title"]
        data = None
        if self.brain:
            data = await self.brain.ask_json(SYSTEM, CONCEPTS.format(
                title=title, idea=tree.data["idea"], style=style_line(spec.get("style") or {}),
                lyrics=("instrumental" if spec.get("instrumental") else (spec.get("lyrics") or "")[:600]), n=n)
                + (f"\nThe person adds: {note}" if note else ""), 1200, 0.9)
        concepts = []
        for c in ((data or {}).get("concepts") or []) if isinstance(data, dict) else []:
            if isinstance(c, dict) and c.get("visual"):
                concepts.append({k: str(c.get(k) or "")[:300] for k in ("name", "title_text", "visual", "palette", "typography")})
        fallback = [
            {"name": "Night glow", "title_text": title, "visual": "A single glowing paper shape floating over dark water, soft "
             "reflections, wide negative space.", "palette": "deep indigo, warm amber", "typography": "thin elegant serif, centred low"},
            {"name": "Bold graphic", "title_text": title, "visual": "Flat geometric shapes and a big circle like a sun, risograph "
             "grain.", "palette": "coral, cream, teal", "typography": "heavy rounded sans-serif across the top"},
            {"name": "Painted dream", "title_text": title, "visual": "A loose watercolour landscape at dusk, brush texture visible.",
             "palette": "lilac, soft gold, grey blue", "typography": "hand-lettered script in a corner"},
        ]
        concepts = (concepts + fallback)[:max(2, min(4, n))]
        for c in concepts:
            c["id"] = "c" + uuid.uuid4().hex[:8]
            c["status"] = "proposed"
        one.setdefault("covers", [])
        one["covers"] += concepts
        self.studio.save(tree)
        return concepts

    async def make_room(self, say) -> bool:
        """Frees memory for Ming; returns whether ACE Music was stopped (to start it again after)."""
        evict = [str(ROOT / "scripts/evict_cache.py"), MING_MODEL, os.environ.get("ACE_MODELS", str(Path.home() / "models/ace-music-v1-flash"))]
        await asyncio.to_thread(subprocess.run, ["python3", *evict], capture_output=True, timeout=300)
        # (no early return on "enough memory": ACE is always paused for a batch, see below; a Ming-tab batch on 12-12
        # skipped the pause through this check and only got through because nothing else was loaded)
        say("asking the Studio to unload its brain")
        try:
            async with httpx.AsyncClient(timeout=30) as h:
                await h.post(f"{STUDIO}/api/memory/release", json={"modules": ["bolt"]})
        except httpx.HTTPError:
            pass
        await asyncio.sleep(5)
        # ACE is always paused: MemAvailable counts the page cache, which CUDA cannot use, and reading Ming's ~50 GB
        # from disk fills that cache, so "enough MemAvailable" with ACE up still ran out of GPU memory at load (12-12)
        say("waiting for ACE Music's queue to empty, then pausing it")
        for _ in range(720):
            try:
                info = await self.studio.ace.info()
                if not info.get("busy") and not info.get("queued"):
                    break
            except Exception:  # noqa: BLE001
                break
            await asyncio.sleep(5)
        await asyncio.to_thread(subprocess.run, [str(ROOT / "scripts/ace.sh"), "stop"], capture_output=True, timeout=120)
        await asyncio.sleep(5)
        return True

    async def render(self, pid: str, nid: str, ids: list[str] | None = None, size: int = 1024, banner: bool = False) -> list[dict]:
        if not self.available()["ok"]:
            raise TreeError(self.available()["why"])
        self.refuse_if_magenta()
        tree = self.studio.store.load(pid)
        one = tree.get(nid)
        todo = [c for c in one.get("covers") or [] if (not ids or c["id"] in ids) and (c["status"] in ("proposed", "failed") or (c["status"] in ("queued", "drawing") and not self.lock.locked()))]
        if not todo:
            raise TreeError("no cover concept to render")
        folder = self.studio.store.node_folder(pid, nid) / "covers"
        folder.mkdir(exist_ok=True)
        jobs = []
        for c in todo:
            c["status"] = "queued"
            jobs.append({"prompt": cover_prompt(c), "width": size, "height": size, "seed": int(c["id"][1:], 16) % 100000,
                         "out": str(folder / f"{c['id']}.png"), "cid": c["id"], "kind": "square"})
            if banner:
                jobs.append({"prompt": cover_prompt(c, "16:9"), "width": 1820, "height": 1024, "seed": int(c["id"][1:], 16) % 100000,
                             "out": str(folder / f"{c['id']}-banner.png"), "cid": c["id"], "kind": "banner"})
        self.studio.save(tree)
        self.studio.spawn(self._run(pid, nid, jobs))
        return todo

    def _apply(self, pid: str, nid: str, result: dict, final: bool, code: int | None = None):
        """Write the worker's finished covers into the take. While the batch runs (final=False) the cover being drawn
        next is marked "drawing"; at the end (final=True) anything never drawn is marked failed."""
        tree = self.studio.store.load(pid)
        one = tree.get(nid)
        done = {Path(j["out"]).name: j for j in result.get("jobs", [])}
        next_up = True
        for c in one.get("covers") or []:
            sq, bn = done.get(f"{c['id']}.png"), done.get(f"{c['id']}-banner.png")
            if sq:
                c.update(status="done" if sq["ok"] else "failed", file=f"covers/{c['id']}.png", seconds=sq["seconds"],
                         error=sq.get("error"))
                if bn and bn["ok"]:
                    c["banner"] = f"covers/{c['id']}-banner.png"
            elif c["status"] in ("queued", "drawing"):
                if final:
                    c.update(status="failed", error=f"the cover worker ended (code {code}); see covers/worker.log")
                else:
                    c["status"] = "drawing" if next_up else "queued"
                    next_up = False
        if not final:
            self.studio.save(tree)
        return tree, one

    async def _batch(self, folder: Path, jobs: list[dict], say, on_partial, pause_info: dict) -> tuple[dict, int | None, bool]:
        """One Ming-Image batch in one model load: room made (ACE paused), the worker started in its own session, its
        pages evicted while it loads, each finished image reported through ``on_partial`` as soon as it is drawn.
        Returns (result, exit code, whether ACE was paused); the caller starts ACE again (see ``_finish``)."""
        say("making room")
        stopped_ace = await self.make_room(say)
        (folder / "jobs.json").write_text(json.dumps(jobs))
        say(f"rendering {len(jobs)} image(s) with Ming-Image")
        env = {**os.environ, "MING_SRC": os.environ.get("MING_SRC", str(Path.home() / "src/Ming-Image")),
               "PYTORCH_CUDA_ALLOC_CONF": "expandable_segments:True"}
        (ROOT / "data").mkdir(exist_ok=True)
        PAUSE.write_text(json.dumps({"ace_paused": stopped_ace, "at": time.time(), **pause_info}))
        (folder / "result.json").unlink(missing_ok=True)
        proc = await asyncio.create_subprocess_exec(
            MING_PY, str(ROOT / "workers/ming_worker.py"),  # the guard matches ".../workers/" in the command line
            "--model", MING_MODEL, "--jobs", str(folder / "jobs.json"), "--result", str(folder / "result.json"),
            stdout=open(folder / "worker.log", "ab"), stderr=subprocess.STDOUT, env=env,
            start_new_session=True)  # an app restart must not kill a render half way
        load_began, shown = time.monotonic(), -1
        squares = [j for j in jobs if j.get("kind") != "banner"]
        while True:
            try:
                code = await asyncio.wait_for(proc.wait(), timeout=3)
                break
            except asyncio.TimeoutError:
                pass
            try:
                partial = json.loads((folder / "result.json").read_text())
            except (OSError, ValueError):
                partial = None
            if not partial or partial.get("load_s") is None:
                say(f"loading Ming-Image from disk ({int(time.monotonic() - load_began) // 60} min so far, usually about 8)")
                # drop the pages Ming has already read: on GB10 the page cache is not usable by CUDA, and ~50 GB of
                # it plus the model's own copy made the move to the GPU run out of memory (12-12, twice)
                await asyncio.to_thread(subprocess.run, ["python3", str(ROOT / "scripts/evict_cache.py"), MING_MODEL],
                                        capture_output=True, timeout=120)
                continue
            finished = len(partial.get("jobs", []))
            if finished != shown:
                shown = finished
                on_partial(partial)
                n_sq = sum(1 for j in partial["jobs"] if not j["out"].endswith("-banner.png"))
                say(f"Ming-Image drawing image {min(n_sq + 1, len(squares))} of {len(squares)}" if finished < len(jobs)
                    else "images drawn, tidying up")
        result = json.loads((folder / "result.json").read_text()) if (folder / "result.json").is_file() else {}
        return result, code, stopped_ace

    async def _finish(self, stopped_ace: bool, say) -> None:
        PAUSE.unlink(missing_ok=True)
        await asyncio.to_thread(subprocess.run, ["python3", str(ROOT / "scripts/evict_cache.py"), MING_MODEL],
                                capture_output=True, timeout=300)  # Ming's 50 GB of cached pages would starve CUDA
        if stopped_ace:
            say("starting ACE Music again")
            await asyncio.to_thread(subprocess.run, [str(ROOT / "scripts/ace.sh"), "start"], capture_output=True, timeout=900)
        self.state.update(busy=False, stage=None)

    def refuse_if_magenta(self) -> None:
        gate = getattr(self, "mrt_gate", None)
        if gate is not None and gate.owner:
            raise TreeError(f"Magenta is running ({gate.owner}); Ming-Image waits until it stops (both need the GPU memory)")

    async def _run(self, pid: str, nid: str, jobs: list[dict]) -> None:
        async with self.lock:
            stopped_ace = False
            began = time.monotonic()

            def say(stage):
                self.state.update(busy=True, stage=stage)
                self.studio.changed(pid)

            try:
                folder = self.studio.store.node_folder(pid, nid) / "covers"
                result, code, stopped_ace = await self._batch(folder, jobs, say, lambda partial: self._apply(pid, nid, partial, final=False),
                                                              {"pid": pid, "node": nid})
                tree, one = self._apply(pid, nid, result, final=True, code=code)
                one["cover_run"] = {"load_s": result.get("load_s"), "peak_gpu_gib": result.get("peak_gpu_gib"),
                                    "total_s": round(time.monotonic() - began, 1), "ace_paused": stopped_ace}
                if not one.get("cover") and any(c["status"] == "done" for c in one["covers"]):
                    one["cover"] = next(c["id"] for c in one["covers"] if c["status"] == "done")
                self.studio.save(tree)
            finally:
                await self._finish(stopped_ace, say)
                self.studio.changed(pid)

    async def recover(self) -> None:
        """At app start: a batch cut off by a restart. If its worker still runs, wait for it and read its results; then
        start ACE Music again if the batch had paused it, and mark covers still queued as failed (retry from the page)."""
        if not PAUSE.is_file():
            return
        try:
            info = json.loads(PAUSE.read_text())
        except ValueError:
            info = {}
        self.state.update(busy=True, stage="finishing a cover batch cut off by a restart")
        while subprocess.run(["pgrep", "-f", "workers/ming_worker.py"], capture_output=True).returncode == 0:
            await asyncio.sleep(10)
        for iid in info.get("images") or []:  # a Ming-tab batch: images never drawn are marked failed
            try:
                path = IMAGES / iid / "item.json"
                it = json.loads(path.read_text())
                if it["status"] != "done":
                    out = IMAGES / iid / "image.png"
                    it.update(status="done" if out.is_file() else "failed",
                              error=None if out.is_file() else "the batch was cut off by a restart; make it again")
                    path.write_text(json.dumps(it, indent=1))
            except (OSError, ValueError):
                pass
        try:
            tree = self.studio.store.load(info.get("pid", ""))
            one = tree.get(info.get("node", ""))
            folder = self.studio.store.node_folder(tree.id, one["id"]) / "covers"
            result = json.loads((folder / "result.json").read_text()) if (folder / "result.json").is_file() else {}
            done = {Path(j["out"]).name: j for j in result.get("jobs", [])}
            for c in one.get("covers") or []:
                sq = done.get(f"{c['id']}.png")
                if sq and sq["ok"]:
                    c.update(status="done", file=f"covers/{c['id']}.png", seconds=sq["seconds"])
                    if done.get(f"{c['id']}-banner.png", {}).get("ok"):
                        c["banner"] = f"covers/{c['id']}-banner.png"
                elif c["status"] in ("queued", "drawing"):
                    c.update(status="failed", error="the render was cut off by a restart; render it again")
            if not one.get("cover") and any(c["status"] == "done" for c in one.get("covers") or []):
                one["cover"] = next(c["id"] for c in one["covers"] if c["status"] == "done")
            self.studio.save(tree)
        except (TreeError, KeyError, ValueError, OSError):
            pass
        PAUSE.unlink(missing_ok=True)
        if info.get("ace_paused") and not await self.studio.ace.ready():
            await asyncio.to_thread(subprocess.run, [str(ROOT / "scripts/ace.sh"), "start"], capture_output=True, timeout=900)
        self.state.update(busy=False, stage=None)

    def choose(self, pid: str, nid: str, cid: str) -> dict:
        tree = self.studio.store.load(pid)
        one = tree.get(nid)
        if not any(c["id"] == cid and c["status"] == "done" for c in one.get("covers") or []):
            raise TreeError("that cover is not rendered")
        one["cover"] = cid
        self.studio.save(tree)
        return one

    def cover_path(self, pid: str, nid: str) -> Path | None:
        one = self.studio.store.load(pid).get(nid)
        c = next((c for c in one.get("covers") or [] if c["id"] == one.get("cover")), None)
        if not c:
            return None
        path = self.studio.store.node_folder(pid, nid) / c["file"]
        return path if path.is_file() else None


BUDGET = int(os.environ.get("GMS_EXPORT_BUDGET", 4_600_000))  # every shared file stays under 5 MB


def probe_seconds(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, timeout=60).stdout
    return float(out.strip() or 0)


def small_cover(cover: Path, out: Path, max_px: int = 1000, max_bytes: int = 300_000) -> Path:
    """The cover as a JPEG of at most ``max_px`` and ``max_bytes`` (quality stepped down until it fits)."""
    for q in (3, 5, 7, 10, 14, 20):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(cover), "-vf", f"scale='min({max_px},iw)':-2",
                        "-q:v", str(q), str(out)], capture_output=True, timeout=60, check=True)
        if out.stat().st_size <= max_bytes:
            break
    return out


def mp3_plan(seconds: float, cover_bytes: int) -> dict:
    """The MP3 bitrate (and channels) that keeps the file under the budget with its cover and tags."""
    room = BUDGET - cover_bytes - 20_000  # tags and frame overhead
    kbps = int(room * 8 / max(seconds, 1) / 1000)
    plan = {"kbps": min(320, kbps), "channels": 2, "note": None}
    if kbps < 64:
        plan.update(channels=1, kbps=max(32, kbps), note="long song: mono at a lower bitrate to stay under 5 MB")
    if kbps < 32:
        plan["note"] = "too long to fit under 5 MB even in mono at 32 kbps"
    return plan


def embed(audio: Path, cover: Path | None, out: Path, title: str = "") -> dict:
    """The take for sharing: an MP3 under 5 MB (bitrate from its length) with the cover (JPEG, at most 1000 px and
    300 KB) as its attached picture and a title; or a FLAC master (full quality, labelled large). FFmpeg."""
    tags = ["-metadata", f"title={title}", "-metadata", "comment=Made with ACE Music (acemusic.ai), AI-generated"]
    pic = None
    if cover:
        pic = small_cover(cover, out.with_name(out.stem + "-cover.jpg")) if out.suffix == ".mp3" else cover
    args = ["ffmpeg", "-v", "error", "-y", "-i", str(audio)]
    if pic:
        args += ["-i", str(pic), "-map", "0:a", "-map", "1:v", "-c:v", "copy" if out.suffix == ".mp3" else "png",
                 "-disposition:v", "attached_pic", "-metadata:s:v", "title=Album cover", "-metadata:s:v", "comment=Cover (front)"]
    else:
        args += ["-map", "0:a"]
    info = {"format": out.suffix[1:]}
    if out.suffix == ".mp3":
        plan = mp3_plan(probe_seconds(audio), pic.stat().st_size if pic else 0)
        args += ["-c:a", "libmp3lame", "-b:a", f"{plan['kbps']}k", "-ac", str(plan["channels"]), "-ar", "48000" if plan["kbps"] >= 96 else "44100",
                 "-id3v2_version", "3"]
        info.update(plan)
    else:
        args += ["-c:a", "copy"]
    subprocess.run(args + tags + [str(out)], capture_output=True, timeout=300, check=True)
    info["bytes"] = out.stat().st_size
    return info


IMAGES = ROOT / "data" / "images"  # images made in the Ming tab, not tied to a song: <id>/image.png + item.json
ASPECTS = {"1:1": (1024, 1024), "1:1 large": (1536, 1536), "16:9": (1820, 1024), "9:16": (1024, 1820), "4:3": (1216, 912),
           "3:4": (912, 1216)}


class Images:
    """The Ming tab: text-to-image without a song (the covers' machinery: ACE paused, pages evicted while Ming loads,
    each image shown as soon as it is drawn), and a gallery of every image made, covers included."""

    def __init__(self, studio, covers: Covers) -> None:
        self.studio, self.covers = studio, covers
        IMAGES.mkdir(parents=True, exist_ok=True)

    def folder(self, iid: str) -> Path:
        if not (iid.startswith("i") and iid[1:].isalnum() and len(iid) == 11):
            raise TreeError("no such image")
        return IMAGES / iid

    def get(self, iid: str) -> dict:
        path = self.folder(iid) / "item.json"
        if not path.is_file():
            raise TreeError("no such image")
        return json.loads(path.read_text())

    def save(self, item: dict) -> None:
        (self.folder(item["id"]) / "item.json").write_text(json.dumps(item, indent=1))

    async def generate(self, prompt: str, aspect: str = "1:1", n: int = 1, seed: int | None = None) -> list[dict]:
        if not self.covers.available()["ok"]:
            raise TreeError(self.covers.available()["why"])
        self.covers.refuse_if_magenta()
        if self.covers.lock.locked():
            raise TreeError("Ming-Image is already drawing; wait for that batch")
        prompt = " ".join((prompt or "").split())[:1500]
        if len(prompt) < 3:
            raise TreeError("describe the image")
        if any(q in prompt for q in ("'", '"', "“", "‘")) and "exactly as written" not in prompt:
            # Ming invents extra lines of text unless told not to (12-12: a poster got made-up subtitles)
            prompt += " Render all text exactly as written. Do not invent additional copy."
        w, h = ASPECTS.get(aspect, ASPECTS["1:1"])
        base = seed if seed is not None else int(time.time()) % 100000
        bid = "b" + uuid.uuid4().hex[:10]
        items = []
        for k in range(max(1, min(4, int(n)))):
            item = {"id": "i" + uuid.uuid4().hex[:10], "prompt": prompt, "aspect": aspect, "width": w, "height": h,
                    "seed": base + 97 * k, "status": "queued", "batch": bid, "at": time.time()}
            self.folder(item["id"]).mkdir(parents=True)
            self.save(item)
            items.append(item)
        self.studio.spawn(self._run(bid, items))
        return items

    async def _run(self, bid: str, items: list[dict]) -> None:
        async with self.covers.lock:
            stopped_ace = False
            began = time.monotonic()
            folder = IMAGES / "_batches" / bid
            folder.mkdir(parents=True, exist_ok=True)
            jobs = [{"prompt": it["prompt"], "width": it["width"], "height": it["height"], "seed": it["seed"],
                     "out": str(self.folder(it["id"]) / "image.png"), "iid": it["id"]} for it in items]

            def say(stage):
                self.covers.state.update(busy=True, stage=stage)

            def apply(result: dict, final: bool = False, code=None):
                done = {j["out"]: j for j in result.get("jobs", [])}
                next_up = True
                for job in jobs:
                    it = self.get(job["iid"])
                    r = done.get(job["out"])
                    if r:
                        it.update(status="done" if r["ok"] else "failed", seconds=r["seconds"], error=r.get("error"))
                    elif final:
                        it.update(status="failed", error=f"the image worker ended (code {code}); see data/images/_batches/{bid}/worker.log")
                    else:
                        it["status"] = "drawing" if next_up else "queued"
                        next_up = False
                    self.save(it)

            try:
                result, code, stopped_ace = await self._batch(folder, jobs, say, apply)
                apply(result, final=True, code=code)
                for job in jobs:
                    it = self.get(job["iid"])
                    it["run"] = {"load_s": result.get("load_s"), "peak_gpu_gib": result.get("peak_gpu_gib"),
                                 "total_s": round(time.monotonic() - began, 1), "ace_paused": stopped_ace}
                    self.save(it)
            except Exception as error:  # noqa: BLE001
                for job in jobs:
                    it = self.get(job["iid"])
                    if it["status"] != "done":
                        it.update(status="failed", error=str(error)[:300])
                        self.save(it)
            finally:
                await self.covers._finish(stopped_ace, say)

    async def _batch(self, folder, jobs, say, apply):
        return await self.covers._batch(folder, jobs, say, apply, {"images": [j["iid"] for j in jobs]})

    def gallery(self) -> list[dict]:
        """Every image: the Ming tab's and every take's covers (and banners), newest first."""
        out = []
        for p in IMAGES.glob("i*/item.json"):
            try:
                it = json.loads(p.read_text())
            except (OSError, ValueError):
                continue
            out.append({"kind": "image", "id": it["id"], "prompt": it["prompt"], "status": it["status"], "at": it["at"],
                        "size": f"{it['width']}x{it['height']}", "seconds": it.get("seconds"), "error": it.get("error"),
                        "url": f"/api/images/{it['id']}/image.png" if it["status"] == "done" else None})
        for entry in self.studio.store.list():
            try:
                tree = self.studio.store.load(entry["id"])
            except TreeError:
                continue
            for nid, one in tree.data["nodes"].items():
                for c in one.get("covers") or []:
                    if c.get("status") != "done":
                        continue
                    out.append({"kind": "cover", "id": c["id"], "pid": tree.id, "nid": nid, "song": tree.data["title"],
                                "take": one.get("letter"), "label": c.get("name"), "prompt": cover_prompt(c), "status": "done",
                                "at": one.get("updated") or tree.data["updated"], "size": "1024x1024", "seconds": c.get("seconds"),
                                "chosen": one.get("cover") == c["id"],
                                "url": f"/api/projects/{tree.id}/nodes/{nid}/{c['file']}"})
        return sorted(out, key=lambda x: -(x.get("at") or 0))

    def source_path(self, ref: dict) -> Path:
        if ref.get("image"):
            path = self.folder(str(ref["image"])) / "image.png"
        else:
            one = self.studio.store.load(str(ref["pid"])).get(str(ref["nid"]))
            c = next((c for c in one.get("covers") or [] if c["id"] == ref.get("cover")), None)
            if not c:
                raise TreeError("no such cover")
            path = self.studio.store.node_folder(str(ref["pid"]), str(ref["nid"])) / c["file"]
        if not path.is_file():
            raise TreeError("that image is not drawn")
        return path

    def use_as_cover(self, ref: dict, pid: str, nid: str) -> dict:
        """Any gallery image becomes a take's chosen cover (copied into the take's covers)."""
        src = self.source_path(ref)
        tree = self.studio.store.load(pid)
        one = tree.get(nid)
        if not one["parent"]:
            raise TreeError("covers belong to a take")
        cid = "c" + uuid.uuid4().hex[:8]
        folder = self.studio.store.node_folder(pid, nid) / "covers"
        folder.mkdir(exist_ok=True)
        # a square cover for exports: centre-crop a non-square picture
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-vf", "crop='min(iw,ih)':'min(iw,ih)'", str(folder / f"{cid}.png")],
                       capture_output=True, timeout=60, check=True)
        prompt = self.get(ref["image"])["prompt"] if ref.get("image") else "from the gallery"
        one.setdefault("covers", []).append({"id": cid, "name": "From the gallery", "title_text": "", "visual": prompt[:300],
                                             "palette": "", "typography": "", "status": "done", "file": f"covers/{cid}.png"})
        one["cover"] = cid
        self.studio.save(tree)
        return one
