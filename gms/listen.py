"""The listening model: the Ghost hears an uploaded recording.

A music captioner (an audio language model; which one, and why, is in CREDITS.md and the measurements below) describes
the recording: genre, mood, instruments, vocals, energy and its sections. The Studio's brain turns that description
into the brief ACE Music reads: the style fields, the instruments, a caption in ACE's own words (the style panel's
"more description" field) and a note for each section of the lyrics. Everything it fills stays editable. ACE Music is
still the only thing that makes music; this only writes words.

One worker at a time, in its own process (workers/listen_worker.py), never beside a Ming batch; the result is cached
beside the upload, so asking again is instant.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

from .covers import mem_available_gib
from .tree import TreeError

ROOT = Path(__file__).resolve().parents[1]
PY = os.environ.get("GMS_LISTEN_PYTHON", str(ROOT / ".venv-listen" / "bin" / "python"))
MODELS = os.environ.get("GMS_LISTEN_MODELS", str(Path.home() / "models" / "gms-models" / "listen"))
MODEL = os.environ.get("GMS_LISTEN_MODEL", "acestep-captioner")
CACHE = ROOT / "data" / "listen-cache"
FOLDERS = {"acestep-captioner": "acestep-captioner", "moss-music": "MOSS-Music-8B-Instruct", "music-flamingo": "music-flamingo-hf"}
# measured on .4 (tests/listen/bench.py, 12-14): ACE-Step Captioner peaks at 17.2 GiB on the GPU and MemAvailable drops
# 25.5 GiB while it runs (weights read from disk included); ~10.6 s for 45 s of music once loaded
GPU_GIB = float(os.environ.get("GMS_LISTEN_GPU_GIB", 19))
NEED_GIB = float(os.environ.get("GMS_LISTEN_NEED_GIB", 27))
GUARD_GIB = float(os.environ.get("GMS_GUARD_GIB", 20))

SYSTEM = ("You turn a music captioner's description of a recording into the brief for ACE Music, a song model. Use only "
          "what the description says; leave a field empty when it does not say. Never name real artists or songs. "
          "Reply with JSON only.")
PROMPT = """The captioner heard this recording ({seconds} s):

\"\"\"{text}\"\"\"

{measured}
Reply with JSON:
{{"genre": "", "subgenre": "", "mood": "", "energy": "", "groove": "", "vocal": "male vocal | female vocal | male rap | duet | choir | instrumental (no vocals)",
  "language": "", "bpm": 0, "keyscale": "e.g. F# minor, or empty",
  "instruments": ["each instrument heard, plain names"],
  "caption": "one paragraph in ACE Music's style (genre, vocal, instrumentation, mood, groove, production, how it develops), at most 450 characters",
  "sections": [{{"name": "Intro | Verse 1 | Pre-Chorus | Chorus | Bridge | Solo | Outro ...", "note": "what plays there, under 60 characters"}}]}}"""

TAG = re.compile(r"^\[([^\]\-]+?)(\s*-\s*[^\]]*)?\]\s*$")


def meminfo_available() -> float:
    for line in open("/proc/meminfo"):
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) / 1048576
    return 0.0


def section_key(name: str) -> str:
    """"Verse 2" and "verse" share a note; "Pre-Chorus" is its own."""
    return re.sub(r"\s*\d+$", "", name.strip().lower())


def annotate_lyrics(lyrics: str, sections: list[dict]) -> str:
    """Lyrics whose bare section tags get the heard section's note ("[Chorus]" -> "[Chorus - full band, gang vocals]").
    Tags that already carry a note are the writer's and stay as they are."""
    notes = {}
    for s in sections:
        k = section_key(str(s.get("name") or ""))
        if k and s.get("note") and k not in notes:
            notes[k] = str(s["note"]).strip()
    out = []
    for line in lyrics.splitlines():
        m = TAG.match(line.strip())
        if m and not m.group(2) and section_key(m.group(1)) in notes:
            line = f"[{m.group(1).strip()} - {notes[section_key(m.group(1))]}]"
        out.append(line)
    return "\n".join(out)


def skeleton(sections: list[dict]) -> str:
    """Section tags alone (no sung lines): the structure of an instrumental, one note per section."""
    return "\n\n".join(f"[{str(s.get('name') or 'Part').strip()}" + (f" - {str(s['note']).strip()}" if s.get("note") else "") + "]"
                       for s in sections if s.get("name"))


class Listener:
    def __init__(self, studio, brain=None, covers=None) -> None:
        self.studio, self.brain, self.covers = studio, brain, covers
        self.lock = asyncio.Lock()
        self.state: dict = {"busy": False, "stage": None}

    def available(self) -> dict:
        folder = Path(MODELS, FOLDERS.get(MODEL, MODEL))
        ok = (folder / "config.json").is_file() and any(folder.glob("*.safetensors"))
        return {"ok": ok, "model": MODEL, "why": None if ok else f"the listening model is not downloaded ({folder.name})", **self.state}

    async def _room(self) -> None:
        """Wait for the memory the worker needs; the Studio's brain is let go first if it is in the way."""
        released = False
        for _ in range(36):
            if mem_available_gib() >= GPU_GIB and meminfo_available() - NEED_GIB >= GUARD_GIB:
                return
            if not released:
                released = True
                try:
                    import httpx
                    async with httpx.AsyncClient(timeout=30) as h:
                        await h.post(os.environ.get("STUDIO_URL", "http://127.0.0.1:7870") + "/api/memory/release", json={"modules": ["bolt"]})
                except Exception:  # noqa: BLE001
                    pass
            await asyncio.to_thread(subprocess.run, ["python3", str(ROOT / "scripts/evict_cache.py"), MODELS], capture_output=True, timeout=120)
            await asyncio.sleep(5)
        raise TreeError(f"not enough free memory to listen ({mem_available_gib():.0f} GB usable by the GPU, {meminfo_available():.0f} GB "
                        f"available; the listening model needs about {GPU_GIB:.0f} GB)")

    @staticmethod
    def cache_path(folder: Path, src: Path) -> Path:
        """Cached by the uploaded file's own bytes (and the model), so the same recording uploaded again is heard at once."""
        raw = next((p for p in sorted(folder.glob("original.*"))), src)
        h = hashlib.sha256()
        with open(raw, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        CACHE.mkdir(parents=True, exist_ok=True)
        return CACHE / f"{h.hexdigest()[:24]}-{MODEL}.json"

    async def hear(self, src: Path, folder: Path) -> dict:
        """The captioner's description of ``src`` (cached in ``folder``/listen-<model>.json)."""
        cache = self.cache_path(folder, src)
        if cache.is_file():
            return json.loads(cache.read_text())
        if not self.available()["ok"]:
            raise TreeError(self.available()["why"])
        if self.covers is not None and self.covers.state.get("busy"):
            raise TreeError("Ming-Image is drawing; listening waits until it is done")
        async with self.lock:
            self.state.update(busy=True, stage="listening to the recording")
            try:
                await self._room()
                out = folder / f"listen-{MODEL}.raw.json"
                env = {**os.environ, "GMS_LISTEN_MODELS": MODELS, "TRANSFORMERS_OFFLINE": "1", "HF_HUB_OFFLINE": "1"}
                proc = await asyncio.create_subprocess_exec(PY, str(ROOT / "workers/listen_worker.py"), MODEL, str(out), str(src),
                                                            stdout=open(folder / "listen.log", "ab"), stderr=subprocess.STDOUT,
                                                            env=env, start_new_session=True)
                code = await proc.wait()
                if code != 0 or not out.is_file():
                    raise TreeError(f"listening failed (code {code}); see {folder.name}/listen.log")
                raw = json.loads(out.read_text())
                one = raw["results"][0]
                if one.get("error") or not one.get("text"):
                    raise TreeError(f"the listening model said nothing ({one.get('error') or 'empty'})")
                got = {"model": MODEL, "text": one["text"], "seconds": one["seconds"], "audio_s": one["audio_s"], "load_s": raw["load_s"]}
                cache.write_text(json.dumps(got, indent=1))
                await asyncio.to_thread(subprocess.run, ["python3", str(ROOT / "scripts/evict_cache.py"), MODELS], capture_output=True, timeout=120)
                return got
            finally:
                self.state.update(busy=False, stage=None)

    async def brief_from(self, heard: dict, measured_bpm: int | None = None) -> dict:
        """The description as brief fields (the brain), or the description alone as the caption when there is no brain.
        A measured tempo is right up to a factor of two (8/8 on the test set, but slow pieces read double); the brain picks
        half, as measured or double to fit what was heard, and nothing else."""
        text = heard["text"]
        fields = None
        measured = (f"The tempo measured from the audio is {measured_bpm} BPM, but it can be off by a factor of two: give bpm as "
                    f"{round(measured_bpm / 2)}, {measured_bpm} or {measured_bpm * 2}, whichever fits the description (a slow ballad "
                    "is rarely above 100).") if measured_bpm else ""
        if self.brain is not None:
            try:
                fields = await self.brain.ask_json(SYSTEM, PROMPT.format(text=text[:3500], seconds=round(heard.get("audio_s") or 0),
                                                                         measured=measured), 900, 0.3)
            except Exception:  # noqa: BLE001
                fields = None
        if not isinstance(fields, dict):
            return {"caption": re.sub(r"\s+", " ", text).strip()[:450], "sections": [], "style": {}, "instruments": []}
        empty = {"", "none", "n/a", "na", "unknown", "null", "-", "not specified"}
        style = {k: str(fields[k]).strip() for k in ("genre", "subgenre", "mood", "energy", "groove", "vocal", "language")
                 if isinstance(fields.get(k), (str, int, float)) and str(fields[k]).strip().lower() not in empty}
        try:
            bpm = int(round(float(fields.get("bpm") or 0)))
            if measured_bpm:  # only a factor-of-two correction of the measurement
                bpm = min((round(measured_bpm / 2), measured_bpm, measured_bpm * 2), key=lambda c: abs(c - bpm)) if bpm else measured_bpm
            if 40 <= bpm <= 220:
                style["bpm"] = bpm
        except (TypeError, ValueError):
            pass
        if re.fullmatch(r"[A-G][#b]? (major|minor)", str(fields.get("keyscale") or "").strip()):
            style["keyscale"] = str(fields["keyscale"]).strip()
        inst = [str(x).strip()[:40] for x in (fields.get("instruments") or []) if str(x).strip()][:8]
        secs = [{"name": str(s.get("name") or "").strip()[:30], "note": str(s.get("note") or "").strip()[:80]}
                for s in (fields.get("sections") or []) if isinstance(s, dict) and s.get("name")][:12]
        caption = re.sub(r"\s+", " ", str(fields.get("caption") or "")).strip()[:600] or re.sub(r"\s+", " ", text).strip()[:450]
        return {"caption": caption, "sections": secs, "style": style, "instruments": inst}

    def apply(self, pid: str, got: dict, keep_tempo: bool = True) -> dict:
        """Write the heard brief into the song's brief: style fields, instruments, the caption (style panel, "more
        description") and section notes on the lyrics. The tempo and key estimates from the audio analysis stay when
        ``keep_tempo`` (they are measured, the model's are heard)."""
        tree = self.studio.store.load(pid)
        b = tree.data["brief"]
        style = dict(b.get("style") or {})
        for k, v in got["style"].items():
            if keep_tempo and k == "keyscale" and style.get(k):  # the measured key stays; the tempo came from the measurement
                continue
            style[k] = v
        upd = {"style": style, "free": got["caption"], "heard": got}
        if got["instruments"]:
            upd["instruments"] = {"picked": got["instruments"]}
        lyrics = b.get("lyrics") or ""
        if got["sections"]:
            if lyrics.strip() and re.search(r"^[^\[\n].*\S", lyrics, re.M):  # sung lines: notes on its bare tags
                upd["lyrics"] = annotate_lyrics(lyrics, got["sections"])
            else:  # nothing sung yet: the heard structure, as tags an instrumental follows (or lines can be added under)
                upd["lyrics"] = skeleton(got["sections"])
        return self.studio.update_brief(pid, **upd)
