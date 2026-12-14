"""The studio's work: projects as trees of takes, each take one ACE Music song, made one after another through ACE
Music's own queue (one GPU: the first take streams while the others wait), followed event by event, saved to disk.

How a take's spec becomes an ACE Music request (``song_request``): the description is composed from the style brief
and the instrument picks (gms/catalog.py), the lyrics are sent as written (empty for an instrumental), the tempo, key,
metre and length go in as plan values, an ABC score (from a MIDI upload, an edited score or the parent take's own
score) goes in as ``score``, and ``abc`` asks ACE Music to write its score first (kept with the take, editable).
A "new ending" take is ACE Music's retake: it keeps the parent take's first seconds and writes the rest again.
"""

from __future__ import annotations

import asyncio
import copy
import random
import re
import time
from pathlib import Path
from typing import Callable

from . import catalog
from .ace import Ace, AceError
from .inputs import Inputs
from .tree import Store, Tree, TreeError

RATE = 48000
DONE = ("complete", "stopped", "failed")


def chorus_replaced(lyrics: str, chorus: str) -> str:
    """The lyrics with every [Chorus ...] section's lines replaced by ``chorus`` (tags kept)."""
    lines = [ln for ln in (chorus or "").strip().splitlines() if ln.strip() and not ln.strip().startswith("[")]
    if not lines:
        return lyrics
    out, skipping = [], False
    for ln in lyrics.splitlines():
        if ln.strip().startswith("["):
            skipping = bool(re.match(r"\[\s*(final\s+)?chorus", ln.strip(), re.I))
            out.append(ln)
            if skipping:
                out.extend(lines)
            continue
        if skipping and ln.strip():
            continue
        out.append(ln)
    return "\n".join(out)


def retag(lyrics: str, note: str) -> str:
    """Every section tag's arrangement note replaced by ``note`` ("[Chorus - Old Band]" -> "[Chorus - String Quartet,
    No Drums]"; an empty note strips them). ACE Music follows these notes more closely than its description, so a
    change of instruments or style is said here too (measured: a caption-only "string quartet, no drums" was ignored)."""
    def one(m):
        name = m.group(1).split(" - ")[0].strip()
        return f"[{name} - {note}]" if note else f"[{name}]"
    return re.sub(r"^\[([^\]\n]+)\]", one, lyrics or "", flags=re.M)


def instrument_note(inst: dict | None) -> str:
    inst = inst or {}
    words = [p.title() for p in (inst.get("picked") or [])[:3]] or [g.title() for g in (inst.get("groups") or [])[:3]]
    words += ["No " + {"drums & percussion": "Drums"}.get(g, g.title()) for g in (inst.get("exclude") or [])[:2]]
    return ", ".join(words)


def abc_with_tempo(abc: str, bpm: int) -> str:
    if re.search(r"^Q:", abc, re.M):
        return re.sub(r"^Q:.*$", f"Q:1/4={int(bpm)}", abc, count=1, flags=re.M)
    return re.sub(r"^(K:.*)$", f"Q:1/4={int(bpm)}\n\\1", abc, count=1, flags=re.M)


def song_request(spec: dict) -> dict:
    style = spec.get("style") or {}
    caption = (spec.get("caption") or "").strip() or catalog.compose_caption(style, spec.get("instruments"), spec.get("free") or "")
    if not caption:
        caption = "An original song."
    lyrics = "" if spec.get("instrumental") else (spec.get("lyrics") or "")
    tags_only = (spec.get("lyrics") or "").strip()
    if spec.get("instrumental") and tags_only and all(re.fullmatch(r"\[[^\]]+\]", ln.strip()) for ln in tags_only.splitlines() if ln.strip()):
        lyrics = tags_only  # an instrumental with a heard (or written) structure: section tags and their notes, no lines
    note = instrument_note(spec.get("instruments"))
    if spec.get("instrumental") and note and not lyrics:  # tags with no lines: an instrumental with a structure and an arrangement
        parts = catalog.STRUCTURES.get(spec.get("structure") or "") or ["Intro", "Theme A", "Theme B", "Bridge", "Theme A", "Outro"]
        lyrics = "\n\n".join(f"[{p} - {note}]" for p in parts)
    room = 4000 - len(caption)
    if len(lyrics) > room:
        lyrics = lyrics[:room]
    req = {"caption": caption, "lyrics": lyrics, **catalog.plan_values(style), "seed": int(spec.get("seed") or 0),
           "abc": bool(spec.get("abc", True)), "streaming": True}
    for k in ("bpm", "keyscale", "timesignature", "duration"):
        if spec.get(k):
            req[k] = spec[k]
    if spec.get("score"):
        req["score"] = spec["score"]
        req["abc"] = True
    if spec.get("reference_tokens"):  # a sound reference (Flash music tokens, gms/audioin.py): a hint to the plan
        req["reference"] = spec["reference_tokens"]
    return req


class Studio:
    def __init__(self, data: Path, ace: Ace | None = None, writer=None) -> None:
        self.data = Path(data)
        self.store = Store(self.data / "projects")
        self.inputs = Inputs(self.data / "uploads")
        self.ace = ace or Ace()
        self.writer = writer
        self.listeners: dict[str, set[asyncio.Queue]] = {}
        self.tasks: set[asyncio.Task] = set()
        self.following: dict[tuple[str, str], asyncio.Task] = {}
        self.on_take: Callable | None = None  # (pid, node) when a take finishes or fails: the Ghost says so
        self.resumed = False

    # ----- plumbing -----

    def changed(self, pid: str) -> None:
        for q in list(self.listeners.get(pid, ())):
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            q.put_nowait(time.monotonic())

    def save(self, tree: Tree) -> None:
        self.store.save(tree)
        self.changed(tree.id)

    def spawn(self, coro) -> asyncio.Task:
        task = asyncio.get_running_loop().create_task(coro)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        return task

    def view(self, pid: str) -> dict:
        tree = self.store.load(pid)
        return {**tree.snapshot(), "chat": self.store.chat(pid)[-80:]}

    # ----- projects -----

    def create(self, idea: str, title: str | None = None) -> Tree:
        tree = Tree.new(idea, title)
        tree.data["brief"]["stage"] = "style_choice"
        self.save(tree)
        return tree

    def brief(self, pid: str) -> dict:
        return self.store.load(pid).data["brief"]

    def update_brief(self, pid: str, **fields) -> dict:
        tree = self.store.load(pid)
        tree.data["brief"].update(fields)
        tree.touch("brief", tree.ghost, fields=sorted(fields))
        self.save(tree)
        return tree.data["brief"]

    def base_spec(self, tree: Tree) -> dict:
        """The brief as a take's spec (what the first round starts from)."""
        b = tree.data["brief"]
        spec = {"style": copy.deepcopy(b.get("style") or {}), "instruments": copy.deepcopy(b.get("instruments") or {}),
                "lyrics": b.get("lyrics") or "", "instrumental": bool(b.get("instrumental")), "inputs": list(b.get("inputs") or []),
                "score": b.get("score") or "", "abc": b.get("abc", True) is not False, "free": b.get("free") or "", "seed": random.randint(1, 999_999)}
        if b.get("title"):
            spec["title"] = b["title"]
        if b.get("reference_tokens"):
            spec["reference_tokens"], spec["reference_name"] = b["reference_tokens"], b.get("reference_name")
        return spec

    def spec_of(self, tree: Tree, nid: str) -> dict:
        one = tree.get(nid)
        return copy.deepcopy(one["spec"]) if one["parent"] else self.base_spec(tree)

    # ----- rounds of takes -----

    def direction_spec(self, tree: Tree, parent_id: str, d: dict, seed: int) -> dict:
        """A child take's spec: the parent's with one creative change (``d['kind']``)."""
        parent = tree.get(parent_id)
        spec = self.spec_of(tree, parent_id)
        spec.pop("retake", None)
        spec["seed"] = seed
        kind = d.get("kind") or "seed"
        parent_score = parent.get("abc_final") if parent["parent"] else None
        style = spec.setdefault("style", {})
        if kind == "style":
            for k in ("genre", "subgenre", "mood", "groove", "energy", "vocal", "production"):
                if d.get(k):
                    style[k] = d[k]
            if isinstance(d.get("instruments"), list) and d["instruments"]:
                from .writer import ensemble_from_list
                spec["instruments"] = ensemble_from_list(d["instruments"])
            if spec.get("lyrics"):  # the old style's arrangement notes would pull the song back
                spec["lyrics"] = retag(spec["lyrics"], instrument_note(spec.get("instruments")) if d.get("instruments") else "")
            if parent_score:
                spec["score"] = parent_score  # the same song (its melody and chords), in the new style
        elif kind == "instruments":
            if isinstance(d.get("instruments"), list) and d["instruments"]:
                from .writer import ensemble_from_list
                spec["instruments"] = ensemble_from_list(d["instruments"])
            elif isinstance(d.get("ensemble"), dict):
                spec["instruments"] = d["ensemble"]
            if spec.get("lyrics"):
                spec["lyrics"] = retag(spec["lyrics"], instrument_note(spec["instruments"]))
            if parent_score:
                spec["score"] = parent_score
        elif kind == "tempo":
            bpm = int(d.get("bpm") or (spec.get("bpm") or style.get("bpm") or 110) * 1.1)
            spec["bpm"] = style["bpm"] = max(40, min(220, bpm))
            if parent_score:
                spec["score"] = abc_with_tempo(parent_score, spec["bpm"])
        elif kind == "key":
            if d.get("keyscale"):
                spec["keyscale"] = style["keyscale"] = str(d["keyscale"])
            spec["score"] = ""  # the parent's score is in the old key: ACE writes a new one in the new key
        elif kind == "lyrics_chorus":
            if d.get("chorus"):
                spec["lyrics"] = chorus_replaced(spec.get("lyrics") or "", d["chorus"])
            spec["score"] = ""
        elif kind == "ending":
            got = (parent.get("timings") or {}).get("audio_s") or 0
            if parent["parent"] and parent.get("ace") and got > 20:
                spec["retake"] = {"node": parent_id, "ace": parent["ace"], "seconds": round(float(d.get("seconds") or got * 0.6), 1)}
        elif kind == "lyrics":
            if "lyrics" in d:
                spec["lyrics"] = d["lyrics"]
            if "instrumental" in d:
                spec["instrumental"] = bool(d["instrumental"])
            spec["score"] = ""
        elif kind == "score":
            spec["score"] = d.get("score") or ""
        elif kind == "edit":  # a custom branch: any of style, instruments, lyrics, score, values
            for k in ("style", "instruments", "lyrics", "instrumental", "score", "bpm", "keyscale", "timesignature", "duration",
                      "free", "caption", "inputs"):
                if k in d:
                    spec[k] = copy.deepcopy(d[k])
        elif kind == "cover":
            spec["score"] = d.get("score") or ""
            spec["inputs"] = list(dict.fromkeys((spec.get("inputs") or []) + [d.get("upload")]))
        return spec

    async def round(self, pid: str, directions: list[dict], at: str | None = None, same_round: bool = False) -> list[dict]:
        """A round of takes at a node (the Ghost's by default), one per direction, queued in ACE Music at once."""
        tree = self.store.load(pid)
        at = at or tree.ghost
        if tree.get(at)["parent"] and tree.get(at)["status"] != "done":
            raise TreeError("that take is not finished yet; its next round comes once it is")
        base_seed = int(tree.data["brief"].get("seed") or 0) or random.randint(1, 900_000)  # a fixed seed: same-seed comparisons
        plans = []
        for i, d in enumerate(directions):
            spec = self.direction_spec(tree, at, d, base_seed + 101 * i)
            plans.append({"label": d.get("label") or d.get("kind") or "take", "change": d.get("kind") or "seed",
                          "why": d.get("why") or "", "spec": spec})
        added = tree.add_options(at, plans, same_round=same_round)
        for one in added:
            one["status"] = "queued"
        self.save(tree)
        self.spawn(self._submit_in_order(pid, [one["id"] for one in added]))
        return added

    async def _submit_in_order(self, pid: str, nids: list[str]) -> None:
        """ACE Music queues songs in the order they arrive: A first (it streams first), then B, C, D."""
        for nid in nids:
            key = (pid, nid)
            ready = asyncio.Event()
            self.following[key] = self.spawn(self._make(pid, nid, ready))
            try:
                await asyncio.wait_for(ready.wait(), 30)
            except asyncio.TimeoutError:
                pass

    def follow(self, pid: str, nid: str) -> None:
        key = (pid, nid)
        if key in self.following and not self.following[key].done():
            return
        self.following[key] = self.spawn(self._make(pid, nid))

    async def _make(self, pid: str, nid: str, submitted: asyncio.Event | None = None) -> None:
        tree = self.store.load(pid)
        one = tree.get(nid)
        spec = one["spec"]
        t0 = time.time()
        try:
            if not one.get("ace"):
                if spec.get("retake"):
                    song = await self.ace.retake(spec["retake"]["ace"], spec["retake"]["seconds"], spec.get("seed") or 1)
                else:
                    req = song_request(spec)
                    song = await self.ace.create(req)
                tree.set(nid, ace=song["id"], status="queued", error=None,
                         timings={"submitted_at": t0}, request={k: v for k, v in (song.get("options") or {}).items() if k != "lyrics"})
                self.save(tree)
            if submitted:
                submitted.set()
            await self._watch(tree, nid)
        except AceError as error:
            if submitted:
                submitted.set()
            tree.set(nid, status="failed", error=str(error)[:400], progress=None)
            self.save(tree)
            if self.on_take:
                self.on_take(pid, tree.get(nid))

    async def _watch(self, tree: Tree, nid: str) -> None:
        one = tree.get(nid)
        sid, seen = one["ace"], 0
        timings = dict(one.get("timings") or {})
        started = timings.get("started_at")
        submitted = timings.get("submitted_at") or time.time()
        last_save = 0.0
        while True:
            try:
                page = await self.ace.events(sid, seen)
            except AceError as error:
                if "unknown session" in str(error):
                    raise
                await asyncio.sleep(2)
                continue
            dirty = False
            prog = dict(tree.get(nid).get("progress") or {})
            for e in page.get("events", []):
                seen = e.get("seq", seen)
                ev = e.get("event")
                if ev == "status" and e.get("samples"):
                    prog["audio_end"] = max(int(prog.get("audio_end") or 0), int(e["samples"]))
                if ev == "status" and e.get("status") == "running" and not started:
                    started = time.time()
                    timings["started_at"] = started
                    timings["waited_s"] = round(started - submitted, 1)
                    dirty = True
                elif ev == "metadata":
                    tree.set(nid, plan=e.get("metadata"))
                    dirty = True
                elif ev == "abc_final":
                    tree.set(nid, abc_final=e.get("text"))
                    dirty = True
                elif ev == "abc":
                    prog["abc_bars"] = (e.get("text") or "").count("|")
                elif ev == "lm_progress":
                    prog.update(stage=e.get("stage"), tokens=e.get("tokens"))
                elif ev == "audio":
                    prog["audio_end"] = int(e.get("end") or 0)
                    if "first_audio_s" not in timings:
                        timings["first_audio_s"] = round(time.time() - (started or submitted), 1)
                        timings["first_audio_from_submit_s"] = round(time.time() - submitted, 1)
                        dirty = True
                elif ev == "fork":
                    prog["kept_s"] = e.get("seconds") or e.get("cut")
                elif ev in ("warning", "error"):
                    prog["message"] = str(e.get("message"))[:300]
            status = page.get("status")
            if status in ("running", "pausing", "paused") and tree.get(nid)["status"] != "running":
                tree.set(nid, status="running")
                dirty = True
            if status in DONE and not page.get("events"):
                break  # (a finished song's last events are read first: the loop goes once more until none are left)
            if status in DONE:
                tree.set(nid, progress=prog)
                continue
            tree.set(nid, progress=prog, timings=timings)
            if dirty or time.monotonic() - last_save > 1.0:
                self.save(tree)
                last_save = time.monotonic()
            await asyncio.sleep(0.5)
        total = time.time() - (started or submitted)
        end = int((tree.get(nid).get("progress") or {}).get("audio_end") or 0)
        timings.update(total_s=round(total, 1), audio_s=round(end / RATE, 1),
                       realtime=round((end / RATE) / total, 2) if total > 0 else None)
        if status == "failed":
            tree.set(nid, status="failed", error=(tree.get(nid).get("progress") or {}).get("message") or "ACE Music failed",
                     timings=timings, progress=None)
        else:
            folder = self.store.node_folder(tree.id, nid)
            files = dict(tree.get(nid)["files"])
            try:
                await self.ace.download(sid, "mp3", folder / "take.mp3")
                files["mp3"] = "take.mp3"
            except AceError as error:
                tree.set(nid, error=str(error)[:200])
            if not tree.get(nid).get("abc_final") and (spec_abc := tree.get(nid)["spec"].get("abc", True)):
                try:  # the score the song was made with ("source": "song"); never a SheetSage2 transcription here
                    got = await self.ace.score(sid)
                    if got.get("source") == "song" and got.get("abc"):
                        tree.set(nid, abc_final=got["abc"])
                except AceError:
                    pass
            if tree.get(nid).get("abc_final"):
                (folder / "score.abc").write_text(tree.get(nid)["abc_final"])
                files["abc"] = "score.abc"
            tree.set(nid, status="done" if status == "complete" else "stopped", files=files, timings=timings,
                     progress={"audio_end": end})
        self.save(tree)
        if self.on_take:
            self.on_take(tree.id, tree.get(nid))

    def resume(self) -> int:
        """After a restart: every take ACE Music had (or was making) is followed again; a take never sent is sent."""
        if self.resumed:
            return 0
        self.resumed = True
        n = 0
        for entry in self.store.list():
            try:
                tree = self.store.load(entry["id"])
            except TreeError:
                continue
            for nid, one in tree.data["nodes"].items():
                if one["parent"] and one["status"] in ("queued", "running"):
                    self.follow(tree.id, nid)
                    n += 1
        return n

    # ----- walking -----

    def choose(self, pid: str, nid: str) -> dict:
        tree = self.store.load(pid)
        one = tree.choose(nid)
        self.save(tree)
        return one

    def goto(self, pid: str, nid: str) -> dict:
        tree = self.store.load(pid)
        one = tree.goto(nid)
        self.save(tree)
        return one

    def mark(self, pid: str, nid: str, favourite: bool | None = None, hidden: bool | None = None) -> dict:
        tree = self.store.load(pid)
        fields = {}
        if favourite is not None:
            fields["favourite"] = bool(favourite)
        if hidden is not None:
            if hidden and nid in tree.active_path():
                raise TreeError("a take on your current path cannot be hidden; go back first")
            fields["hidden"] = bool(hidden)
        one = tree.set(nid, **fields)
        self.save(tree)
        return one

    async def stop(self, pid: str, nid: str) -> dict:
        tree = self.store.load(pid)
        one = tree.get(nid)
        if one.get("ace") and one["status"] in ("queued", "running"):
            await self.ace.stop(one["ace"])
        return one

    def retry(self, pid: str, nid: str) -> dict:
        tree = self.store.load(pid)
        one = tree.get(nid)
        if one["status"] not in ("failed", "stopped"):
            return one
        tree.set(nid, status="queued", ace=None, error=None, progress=None, timings={})
        self.save(tree)
        self.follow(pid, nid)
        return one
