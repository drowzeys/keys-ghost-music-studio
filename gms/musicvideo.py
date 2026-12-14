"""Music videos for a take: the Ghost writes two or three storyboards from the song (its sections, lyrics, style and
length), the person picks one, its shots are rendered as MiniMax H3 clips and cut to the song, with the song as the
sound (H3's own sound muted). The clips are rendered by the local Imagination Studio's queue (POST /api/jobs, kind
"video"; FastH3, 8 passes with sparse attention), the one place renders run on this machine (its memory guard,
cooling gaps and one-job-at-a-time queue), never by a process of this app.

The NVIDIA MiniMax-H3-NVFP4 checkpoint (when downloaded) is not used yet: it ships for TensorRT-LLM on
B300/GB300; running it here needs a Diffusers development build with the MiniMax-H3 modular pipeline and an NVFP4
kernel path (a new environment of several GB, which the internal disk has no room for).

Every finished video is kept under 5 MB (the bitrate chosen from its length), H.264 High yuv420p, constant 24 fps,
AAC-LC, +faststart (X- and Photos-safe), 1280x720.
"""

from __future__ import annotations

import asyncio
import json
import os
import random
import re
import subprocess
import time
import uuid
from pathlib import Path

import httpx

from . import machine
from .tree import TreeError
from .writer import SYSTEM, style_line

STUDIO = os.environ.get("STUDIO_URL", "http://127.0.0.1:7870")
ROOT = Path(__file__).resolve().parents[1]
VIDEO_PAUSE = ROOT / "data" / "ace-paused-by-video.json"  # ace_keeper leaves ACE down while a video needs its room
BUDGET = int(os.environ.get("GMS_EXPORT_BUDGET", 4_600_000))
PRESET = os.environ.get("GMS_MV_PRESET", "small")  # 864x480; "native" is 1344x768
QUALITY = os.environ.get("GMS_MV_QUALITY", "fh8")

BOARD = ("Song: {title}\nIdea: {idea}\nStyle: {style}\nLength: {seconds:.0f} s\nSections and lyrics:\n{lyrics}\n\nWrite {n} clearly "
         "different music-video storyboards for this song (different visual concept, place, palette and camera language each). "
         "Each storyboard has {shots} shots that cover the song in order, {each:.0f} seconds each. Each shot is a short film clip "
         "for a video model: what the camera sees, the light, the movement of subject and camera, in two plain sentences. No "
         "real or famous people, no logos, no text on screen, nothing that imitates an existing music video. The sound of the "
         "clips is not used. Each storyboard has one lead person, described once (age, look, hair, clothes) and written "
         "out in full in every shot they appear in, so the video model draws the same person each time. Reply as JSON: "
         "{{\"boards\": [{{\"name\": \"two to four words\", \"concept\": \"one sentence\", \"lead\": \"the lead person, one "
         "phrase\", \"shots\": [{{\"section\": \"which part of the song\", \"prompt\": \"the clip\"}}]}}]}}")
# a shot that shows someone but does not describe them gets the board's lead (H3 otherwise draws a new person each shot)
PERSON = re.compile(r"\b(subject|person|figure|someone|man|woman|girl|boy|face|hands?)\b", re.I)


def with_lead(prompt: str, lead: str) -> str:
    if not lead or lead.lower() in prompt.lower() or not PERSON.search(prompt):
        return prompt
    return f"{prompt.rstrip()} The person is {lead}."


def sections(lyrics: str) -> list[str]:
    return [m.group(1).split(" - ")[0] for m in re.finditer(r"^\[([^\]\n]+)\]", lyrics or "", re.M)]


class MusicVideos:
    def __init__(self, studio, brain) -> None:
        self.studio, self.brain = studio, brain
        self.lock = asyncio.Lock()
        self.state: dict = {"busy": False, "stage": None}
        self.studio_missing: str | None = None
        self.studio_checked = 0.0

    def available(self) -> dict:
        """Music videos are rendered by the Imagination Studio's queue: off when this machine turns them off or when no
        Studio answered at STUDIO_URL the last time it was asked (``health``)."""
        off = machine.disabled("music_video") or self.studio_missing
        return {"ok": not off, "why": off, **self.state}

    async def health(self) -> dict:
        """available(), asking the Studio at most every 30 s whether it is there."""
        if not machine.disabled("music_video") and time.monotonic() - self.studio_checked > 30:
            self.studio_checked = time.monotonic()
            try:
                async with httpx.AsyncClient(timeout=3) as h:
                    await h.get(f"{STUDIO}/api/bolt/state")  # any answer means a Studio is there
                self.studio_missing = None
            except httpx.HTTPError:
                self.studio_missing = (f"music videos are rendered by the Imagination Studio's queue (MiniMax H3), and no "
                                       f"Studio answers at {STUDIO} on this machine")
        return self.available()

    def plan_shots(self, seconds: float) -> tuple[int, float]:
        """Shots of 6-10 s that cover the song (at most 18: the queue makes them one after another)."""
        n = max(2, min(18, round(seconds / 8)))
        return n, seconds / n

    async def propose(self, pid: str, nid: str, n: int = 2) -> list[dict]:
        tree = self.studio.store.load(pid)
        one = tree.get(nid)
        if not one["parent"] or one["status"] != "done":
            raise TreeError("a music video needs a finished take")
        spec = one["spec"]
        seconds = float((one.get("timings") or {}).get("audio_s") or 60)
        shots, each = self.plan_shots(seconds)
        title = spec.get("title") or tree.data["brief"].get("title") or tree.data["title"]
        data = None
        if self.brain:
            data = await self.brain.ask_json(SYSTEM, BOARD.format(
                title=title, idea=tree.data["idea"], style=style_line(spec.get("style") or {}), seconds=seconds,
                lyrics=("instrumental" if spec.get("instrumental") else (spec.get("lyrics") or "")[:1500]), n=n, shots=shots, each=each),
                2500, 0.9)
        boards = []
        for b in ((data or {}).get("boards") or []) if isinstance(data, dict) else []:
            got = [s for s in (b.get("shots") or []) if isinstance(s, dict) and s.get("prompt")]
            if got:
                lead = str(b.get("lead") or "").strip().rstrip(".")[:200]
                boards.append({"name": str(b.get("name") or "Storyboard")[:60], "concept": str(b.get("concept") or "")[:300],
                               **({"lead": lead} if lead else {}),
                               "shots": [{"section": str(s.get("section") or "")[:40],
                                          "prompt": with_lead(str(s["prompt"])[:500], lead)} for s in got]})
        if not boards:
            secs = sections(spec.get("lyrics") or "") or ["Part"] * shots
            places = ["a quiet city street at dusk with rain on the glass", "a sunlit field of tall grass in the wind",
                      "a dim room lit by a single warm lamp", "an empty beach at blue hour with slow waves"]
            for k in range(n):
                place = places[k % len(places)]
                boards.append({"name": ["Night city", "Open field", "Lamp light", "Blue hour"][k % 4], "concept": f"the song in {place}",
                               "shots": [{"section": secs[i % len(secs)], "prompt": f"{place[0].upper() + place[1:]}, shot {i + 1}: the camera "
                                          "moves slowly, light shifts gently with the music."} for i in range(shots)]})
        out = []
        for b in boards[:n]:
            # exactly ``shots`` shots, each ``each`` seconds (a board with fewer repeats its last ones)
            ss = (b["shots"] * (shots // max(1, len(b["shots"])) + 1))[:shots]
            out.append({**b, "id": "v" + uuid.uuid4().hex[:8], "status": "proposed", "each_s": round(each, 2),
                        "shots": [{**s, "seconds": round(each, 2), "status": "planned"} for s in ss]})
        # new proposals replace the old ones nobody rendered; rendered and rendering videos stay
        one["videos"] = [v for v in one.get("videos") or [] if v.get("status") != "proposed"] + out
        self.studio.save(tree)
        return out

    async def render(self, pid: str, nid: str, vid: str) -> dict:
        if not (await self.health())["ok"]:
            raise TreeError(self.available()["why"])
        tree = self.studio.store.load(pid)
        one = tree.get(nid)
        v = next((x for x in one.get("videos") or [] if x["id"] == vid), None)
        if not v:
            raise TreeError("no such storyboard")
        if v["status"] in ("rendering", "queued"):
            return v
        v["status"] = "queued"
        self.studio.save(tree)
        self.studio.spawn(self._run(pid, nid, vid))
        return v

    async def pause_ace(self, why: str) -> None:
        """ACE Music steps aside for the rest of this video (its ~16 GB), as it does for a cover batch."""
        VIDEO_PAUSE.write_text(json.dumps({"at": time.time(), "why": why[:300]}))
        await asyncio.to_thread(subprocess.run, [str(ROOT / "scripts/ace.sh"), "stop"], capture_output=True, timeout=300)
        await asyncio.sleep(10)

    async def recut(self, pid: str, nid: str, vid: str) -> dict:
        """A finished video cut again from its clips (no new renders), e.g. after the size rules change."""
        tree = self.studio.store.load(pid)
        v = next((x for x in tree.get(nid).get("videos") or [] if x["id"] == vid), None)
        if not v or v["status"] != "done":
            raise TreeError("only a finished video can be cut again")
        folder = self.studio.store.node_folder(pid, nid) / "video" / vid
        clips = [folder / f"clip{i:02d}.mp4" for i in range(len(v["shots"]))]
        if not all(c.is_file() for c in clips):
            raise TreeError("its clips are not all here any more")
        info = await asyncio.to_thread(self.assemble, pid, nid, clips, folder)
        tree = self.studio.store.load(pid)
        v = next(x for x in tree.get(nid)["videos"] if x["id"] == vid)
        v["export"] = info
        v.pop("error", None)
        self.studio.save(tree)
        return v

    async def _job(self, h: httpx.AsyncClient, prompt: str, seconds: float, seed: int, title: str) -> dict:
        r = await h.post(f"{STUDIO}/api/jobs", json={"kind": "video", "title": title,
                                                     "params": {"prompt": prompt, "preset": PRESET, "quality": QUALITY,
                                                                "seconds": max(4, min(15, seconds)), "seed": seed}})
        job = r.json()
        if "id" not in job and "needs about" in str(job) and not VIDEO_PAUSE.is_file():
            # the Studio's admission said there is not room for H3 beside ACE Music (12-14: 61 GB needed, 55 usable):
            # ACE steps aside for the rest of the video, as for a cover batch, and comes back when it is done
            await self.pause_ace(str(job))
            return await self._job(h, prompt, seconds, seed, title)
        if "id" not in job:
            raise RuntimeError(f"the Studio refused the clip: {str(job)[:200]}")
        while True:
            s = (await h.get(f"{STUDIO}/api/jobs/{job['id']}")).json()
            if s["status"] in ("done", "failed", "cancelled"):
                return s
            await asyncio.sleep(3)

    async def _run(self, pid: str, nid: str, vid: str) -> None:
        async with self.lock:
            folder = self.studio.store.node_folder(pid, nid) / "video" / vid
            folder.mkdir(parents=True, exist_ok=True)
            began = time.time()

            def update(**fields):
                tree = self.studio.store.load(pid)
                v = next(x for x in tree.get(nid)["videos"] if x["id"] == vid)
                v.update(fields)
                self.studio.save(tree)
                return v

            try:
                tree = self.studio.store.load(pid)
                v = next(x for x in tree.get(nid)["videos"] if x["id"] == vid)
                seed = random.randint(1, 999_999)
                clips = []
                async with httpx.AsyncClient(timeout=60) as h:
                    for i, shot in enumerate(v["shots"]):
                        done = folder / f"clip{i:02d}.mp4"
                        if shot.get("status") == "done" and done.is_file() and done.stat().st_size > 0:
                            clips.append(done)  # a render that stopped part-way (the Studio's guard, a restart) resumes here
                            continue
                        self.state.update(busy=True, stage=f"clip {i + 1} of {len(v['shots'])}")
                        update(status="rendering", progress={"at": i, "of": len(v["shots"])})
                        t0 = time.time()
                        s = await self._job(h, shot["prompt"] + " No text on screen.", shot["seconds"], seed + i,
                                            f"Ghost Music Studio · {v['name']} · {i + 1}/{len(v['shots'])}")
                        if s["status"] != "done" and "protect the machine" in str(s.get("error")) and not VIDEO_PAUSE.is_file():
                            # admitted, then stopped by the Studio's guard as H3 grew beside ACE Music (12-14, twice):
                            # ACE steps aside for the rest of the video and this clip is tried once more
                            await self.pause_ace(str(s.get("error")))
                            s = await self._job(h, shot["prompt"] + " No text on screen.", shot["seconds"], seed + i,
                                                f"Ghost Music Studio · {v['name']} · {i + 1}/{len(v['shots'])}")
                        if s["status"] != "done" or not s.get("outputs"):
                            raise RuntimeError(f"clip {i + 1}: {s.get('error') or s['status']}")
                        clip = folder / f"clip{i:02d}.mp4"
                        async with h.stream("GET", f"{STUDIO}/files/{s['outputs'][0]}", timeout=300) as r:
                            with open(clip, "wb") as out:
                                async for chunk in r.aiter_bytes(1 << 16):
                                    out.write(chunk)
                        clips.append(clip)
                        tree = self.studio.store.load(pid)
                        vv = next(x for x in tree.get(nid)["videos"] if x["id"] == vid)
                        vv["shots"][i].update(status="done", render_s=round(time.time() - t0, 1), job=s["id"])
                        self.studio.save(tree)
                self.state.update(stage="cutting the video to the song")
                info = await asyncio.to_thread(self.assemble, pid, nid, clips, folder)
                update(status="done", file=f"video/{vid}/music-video.mp4", export=info, total_s=round(time.time() - began, 1),
                       progress=None, error=None)
            except Exception as error:  # noqa: BLE001
                update(status="failed", error=str(error)[:300], progress=None)
            finally:
                self.state.update(busy=False, stage=None)
                if VIDEO_PAUSE.is_file():  # ACE Music stepped aside for this video: it comes back now
                    VIDEO_PAUSE.unlink(missing_ok=True)
                    await asyncio.to_thread(subprocess.run, [str(ROOT / "scripts/ace.sh"), "start"], capture_output=True, timeout=900)
                self.studio.changed(pid)

    def assemble(self, pid: str, nid: str, clips: list[Path], folder: Path) -> dict:
        """The clips joined (silent), cut to the song's length, the song as the sound, under 5 MB, 1280x720 24 fps CFR."""
        node_folder = self.studio.store.node_folder(pid, nid)
        song = node_folder / "take.flac" if (node_folder / "take.flac").is_file() else node_folder / "take.mp3"
        seconds = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(song)],
                                       capture_output=True, text=True).stdout or 0)
        lst = folder / "clips.txt"
        lst.write_text("".join(f"file '{c.name}'\n" for c in clips))
        joined = folder / "joined.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-an", "-vf",
                        "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=24",
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "16", str(joined)], capture_output=True, timeout=1800, check=True)
        # the sound keeps at most about half the 4.6 MB (a 3-minute song at 128 kbps alone was 2.85 MB: 5.25 MB in all, 12-14)
        audio_kbps = 128 if seconds <= 150 else 96 if seconds <= 200 else 80
        video_kbps = max(60, int((BUDGET - 80_000) * 8 / max(seconds, 1) / 1000) - audio_kbps)
        out = folder / "music-video.mp4"
        args = ["ffmpeg", "-v", "error", "-y", "-stream_loop", "-1", "-i", str(joined), "-i", str(song), "-map", "0:v", "-map", "1:a",
                "-t", f"{seconds:.2f}", "-vf", f"fade=t=out:st={max(0, seconds - 1.5):.2f}:d=1.5,format=yuv420p",
                "-c:v", "libx264", "-profile:v", "high", "-level", "4.1", "-pix_fmt", "yuv420p", "-r", "24", "-fps_mode", "cfr",
                "-b:v", f"{video_kbps}k", "-maxrate", f"{int(video_kbps * 1.5)}k", "-bufsize", f"{video_kbps * 2}k",
                "-c:a", "aac", "-b:a", f"{audio_kbps}k", "-ac", "2", "-ar", "48000", "-movflags", "+faststart",
                "-metadata", "comment=Made with ACE Music (acemusic.ai) and MiniMax H3; AI-generated", str(out)]
        subprocess.run(args, capture_output=True, timeout=1800, check=True)
        size = out.stat().st_size
        if size > BUDGET:
            video_kbps = max(50, int(video_kbps * BUDGET / size * 0.95))
            args[args.index("-b:v") + 1] = f"{video_kbps}k"
            args[args.index("-maxrate") + 1] = f"{int(video_kbps * 1.5)}k"
            args[args.index("-bufsize") + 1] = f"{video_kbps * 2}k"
            subprocess.run(args, capture_output=True, timeout=1800, check=True)
            size = out.stat().st_size
        hq = folder / "music-video-hq.mp4"  # beside the <5 MB one: the same cut at full quality, the song at 256 kbps
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-stream_loop", "-1", "-i", str(joined), "-i", str(song), "-map", "0:v", "-map", "1:a",
                        "-t", f"{seconds:.2f}", "-vf", f"fade=t=out:st={max(0, seconds - 1.5):.2f}:d=1.5,format=yuv420p",
                        "-c:v", "libx264", "-profile:v", "high", "-preset", "slow", "-crf", "18", "-r", "24", "-fps_mode", "cfr",
                        "-c:a", "aac", "-b:a", "256k", "-ac", "2", "-ar", "48000", "-movflags", "+faststart",
                        "-metadata", "comment=Made with ACE Music (acemusic.ai) and MiniMax H3; AI-generated", str(hq)],
                       capture_output=True, timeout=3600)
        joined.unlink(missing_ok=True)
        return {"hq_bytes": hq.stat().st_size if hq.is_file() else None, "bytes": size, "seconds": round(seconds, 1), "video_kbps": video_kbps, "audio_kbps": audio_kbps, "size": "1280x720",
                "under_5mb": size < 5_000_000}
