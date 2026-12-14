"""Ghost Music Studio's HTTP side.

    GET  /                                         the page
    GET  /static/{file}                            its files
    GET  /api/health                               ACE Music, the brain, the voice
    GET  /api/catalog                              genres, moods, grooves, keys, instruments, ensembles (hard vs hint)
    GET  /api/credits                              who made what this app runs on
    GET  /api/projects                             the songs, newest first
    POST /api/projects                             {"idea"}: a new song; the Ghost opens the conversation
    GET  /api/projects/{p}                         the tree, the brief and the chat
    GET  /api/projects/{p}/events                  the same as server-sent events, each time it changes
    POST /api/projects/{p}/say                     {"text"}: what the person types (or says)
    POST /api/projects/{p}/act                     {"action", "payload"}: a button
    POST /api/projects/{p}/brief                   {"style"?, "instruments"?, "lyrics"?, ...}: edits from the panels
    POST /api/projects/{p}/mark                    {"node", "favourite"?, "hidden"?}
    POST /api/projects/{p}/stop | retry            {"node"}
    GET  /api/projects/{p}/nodes/{n}/pcm           the take's audio so far (float32 stereo 48 kHz), ?start=&end=
    GET  /api/projects/{p}/nodes/{n}/take.mp3      the finished take; .../score.abc its score
    POST /api/uploads                              the file as the body, X-Filename header: audio, video or MIDI
    GET  /api/uploads, /api/uploads/{u}            what each became; .../audio.mp3 and .../score.abc
    POST /api/tts                                  {"text"}: the Ghost's voice (when a voice engine is up)
    POST /api/asr                                  16 kHz mono float32: the person's words (when an ASR engine is up)
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import time
from pathlib import Path
from urllib.parse import unquote

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse

from . import catalog, credits, machine
from .ace import Ace, AceError
from .agent import Agent
from .brain import Brain
from .listen import Listener
from .audioin import AudioIn
from . import mastering
from .covers import ASPECTS, Covers, Images, embed
from .videoexport import TooLong, make_video
from .live import ACE_PAUSE, Jams, LiveSession, Magenta, MRTGate, send_to_song
from .musicvideo import MusicVideos
from .inputs import InputError, MAX_BYTES
from .service import Studio
from .tree import TreeError
from .voice import Voice
from .writer import Writer

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "static"
DATA = Path(os.environ.get("GMS_DATA", ROOT / "data")).expanduser()
TYPES = {".js": "text/javascript", ".css": "text/css", ".html": "text/html", ".svg": "image/svg+xml", ".png": "image/png",
         ".mp3": "audio/mpeg", ".abc": "text/plain; charset=utf-8", ".json": "application/json"}


def build() -> FastAPI:
    app = FastAPI(title="Ghost Music Studio")
    brain = Brain()
    writer = Writer(brain if brain.mode != "off" else None)
    studio = Studio(DATA, Ace(), writer)
    agent = Agent(studio, writer, brain if brain.mode != "off" else None)
    studio.on_take = agent.on_take
    voice = Voice()
    covers = Covers(studio, brain if brain.mode != "off" else None)
    agent.covers = covers
    gate = MRTGate(studio, covers)  # one Magenta process at a time, admitted only with room (12-12 memory incident)
    covers.mrt_gate = gate
    magenta = Magenta()
    jams = Jams(studio, gate, magenta)
    agent.jams = jams
    live = LiveSession(studio, gate, magenta)
    images = Images(studio, covers)
    audioin = AudioIn(studio, covers)
    agent.audioin = audioin
    listener = Listener(studio, brain if brain.mode != "off" else None, covers)
    agent.listener = listener
    mv = MusicVideos(studio, brain if brain.mode != "off" else None)
    app.state.studio, app.state.agent, app.state.brain, app.state.voice = studio, agent, brain, voice

    def bad(error: Exception, code: int = 400):
        return JSONResponse({"error": str(error)}, status_code=code)

    async def body_of(request: Request) -> dict:
        try:
            body = await request.json()
        except ValueError:
            return {}
        return body if isinstance(body, dict) else {}

    @app.on_event("startup")
    async def startup():
        studio.resume()
        studio.spawn(covers.recover())
        studio.spawn(ace_keeper())
        from .musicvideo import VIDEO_PAUSE as _VP
        if _VP.is_file():  # a music video had paused ACE and the app restarted (the render died with it)
            _VP.unlink(missing_ok=True)
            studio.spawn(asyncio.to_thread(subprocess.run, [str(ROOT / "scripts/ace.sh"), "start"], capture_output=True, timeout=900))
        if ACE_PAUSE.is_file():  # Magenta paused ACE and the app restarted (its engine died with it): ACE comes back
            ACE_PAUSE.unlink(missing_ok=True)
            studio.spawn(asyncio.to_thread(subprocess.run, [str(ROOT / "scripts/ace.sh"), "start"], capture_output=True, timeout=900))

    async def ace_keeper():
        """Brings ACE Music back if it is down for 2 minutes and no cover batch has paused it on purpose (e.g. after the
        memory guard killed it, 12-12: it stayed down until restarted by hand)."""
        from .covers import PAUSE
        from .musicvideo import VIDEO_PAUSE
        down_since = None
        while True:
            await asyncio.sleep(30)
            if PAUSE.is_file() or ACE_PAUSE.is_file() or VIDEO_PAUSE.is_file() or gate.owner or covers.state.get("busy") or await studio.ace.ready():
                down_since = None
                continue
            down_since = down_since or time.monotonic()
            if time.monotonic() - down_since >= 120:
                await asyncio.to_thread(subprocess.run, [str(ROOT / "scripts/ace.sh"), "start"], capture_output=True, timeout=900)
                down_since = None

    @app.get("/")
    def page():
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})

    @app.get("/tutorial")
    def tutorial():
        # with the slash, the page's relative media/ paths work here and when the file is opened from the repo
        return RedirectResponse("/tutorial/", status_code=307)

    @app.get("/tutorial/{name:path}")
    def tutorial_file(name: str):
        if name in ("", "index.html"):
            page = ROOT / "docs" / "tutorial" / "index.html"
            if not page.is_file():
                return bad(TreeError("no tutorial yet"), 404)
            return FileResponse(page, headers={"Cache-Control": "no-cache"})
        base = (ROOT / "docs" / "tutorial").resolve()
        path = (base / name).resolve()
        if base not in path.parents or not path.is_file():
            return JSONResponse({"error": "not found"}, status_code=404)
        types = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp", ".md": "text/markdown; charset=utf-8", ".mp4": "video/mp4"}
        return FileResponse(path, media_type=types.get(path.suffix), headers={"Cache-Control": "max-age=3600"})

    @app.get("/static/{name:path}")
    def static(name: str):
        path = (STATIC / name).resolve()
        if not str(path).startswith(str(STATIC.resolve())) or not path.is_file():
            return JSONResponse({"error": "not found"}, status_code=404)
        return FileResponse(path, media_type=TYPES.get(path.suffix), headers={"Cache-Control": "no-cache"})

    @app.get("/api/health")
    async def health():
        try:
            info = await studio.ace.info()
        except AceError as error:
            info = {"readiness": "down", "error": str(error)}
        return {"ace": {k: info.get(k) for k in ("readiness", "busy", "lm_backend", "audio_backend", "flash_precision", "queued",
                                                  "running", "error")},
                "brain": await brain.state(), "voice": await voice.state(), "covers": covers.available(), "jam": jams.available(), "music_video": await mv.health(), "audio_in": audioin.available(), "listen": listener.available(), "machine": machine.summary()}

    @app.get("/api/catalog")
    def get_catalog():
        return catalog.catalog()

    @app.get("/api/credits")
    def get_credits():
        return credits.CREDITS

    @app.get("/api/projects")
    def projects():
        return {"projects": studio.store.list()}

    @app.post("/api/projects")
    async def create(request: Request):
        body = await body_of(request)
        try:
            tree = studio.create(str(body.get("idea") or ""), body.get("title"))
        except TreeError as error:
            return bad(error)
        agent.start(tree.id)
        return studio.view(tree.id)

    @app.get("/api/projects/{pid}")
    def project(pid: str):
        try:
            return studio.view(pid)
        except TreeError as error:
            return bad(error, 404)

    @app.get("/api/projects/{pid}/events")
    async def events(pid: str, request: Request):
        try:
            studio.view(pid)
        except TreeError as error:
            return bad(error, 404)
        queue: asyncio.Queue = asyncio.Queue(maxsize=1)
        studio.listeners.setdefault(pid, set()).add(queue)

        async def stream():
            try:
                yield f"data: {json.dumps(studio.view(pid))}\n\n"
                while not await request.is_disconnected():
                    try:
                        await asyncio.wait_for(queue.get(), 15)
                    except asyncio.TimeoutError:
                        yield ": still here\n\n"
                        continue
                    await asyncio.sleep(0.25)
                    yield f"data: {json.dumps(studio.view(pid))}\n\n"
            finally:
                studio.listeners.get(pid, set()).discard(queue)

        return StreamingResponse(stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    async def guarded(call):
        try:
            return JSONResponse({"ok": True, "line": await call()})
        except (TreeError, InputError) as error:
            return bad(error, 409)
        except AceError as error:
            return bad(error, 503)
        except KeyError as error:
            return bad(TreeError(f"missing {error}"))

    @app.post("/api/projects/{pid}/say")
    async def say(pid: str, request: Request):
        body = await body_of(request)
        return await guarded(lambda: agent.chat(pid, str(body.get("text") or "")))

    @app.post("/api/projects/{pid}/act")
    async def act(pid: str, request: Request):
        body = await body_of(request)
        action = str(body.get("action") or "")
        payload = body.get("payload") if isinstance(body.get("payload"), dict) else {}
        if action == "retry":
            return await guarded(lambda: _sync(studio.retry(pid, str(payload["node"]))))
        return await guarded(lambda: agent.action(pid, action, payload))

    async def _sync(value):
        return value

    @app.post("/api/projects/{pid}/brief")
    async def brief(pid: str, request: Request):
        body = await body_of(request)
        allowed = {k: body[k] for k in ("style", "instruments", "lyrics", "instrumental", "free", "structure", "title", "abc", "seed",
                                        "reference_tokens", "reference_name")
                   if k in body}
        try:
            return {"brief": studio.update_brief(pid, **allowed)}
        except TreeError as error:
            return bad(error, 404)

    @app.post("/api/projects/{pid}/mark")
    async def mark(pid: str, request: Request):
        body = await body_of(request)
        try:
            return {"node": studio.mark(pid, str(body.get("node")), body.get("favourite"), body.get("hidden"))}
        except TreeError as error:
            return bad(error, 409)

    @app.post("/api/projects/{pid}/stop")
    async def stop(pid: str, request: Request):
        body = await body_of(request)
        return await guarded(lambda: studio.stop(pid, str(body.get("node"))))

    @app.get("/api/projects/{pid}/nodes/{nid}/pcm")
    async def pcm(pid: str, nid: str, start: int = 0, end: int = 0):
        try:
            one = studio.store.load(pid).get(nid)
        except TreeError as error:
            return bad(error, 404)
        have = int((one.get("progress") or {}).get("audio_end") or 0)
        end = min(end or have, have, start + 32 * 48000)
        if not one.get("ace") or end <= start:
            return Response(b"", media_type="application/octet-stream", headers={"X-Audio-End": str(have)})
        try:
            data = await studio.ace.pcm(one["ace"], start, end)
        except AceError as error:
            return bad(error, 503)
        return Response(data, media_type="application/octet-stream", headers={"X-Audio-End": str(have), "Cache-Control": "no-store"})

    @app.get("/api/projects/{pid}/nodes/{nid}/take.mp3")
    def take_mp3(pid: str, nid: str):
        return node_file(pid, nid, "take.mp3")

    @app.get("/api/projects/{pid}/nodes/{nid}/score.abc")
    def score_abc(pid: str, nid: str):
        return node_file(pid, nid, "score.abc")

    def node_file(pid: str, nid: str, name: str):
        try:
            path = studio.store.node_folder(pid, nid) / name
        except TreeError as error:
            return bad(error, 404)
        if not path.is_file():
            return bad(TreeError("not made yet"), 404)
        return FileResponse(path, media_type=TYPES.get(path.suffix), filename=f"ghost-music-{nid}{path.suffix}")

    @app.post("/api/projects/{pid}/nodes/{nid}/covers")
    async def cover_action(pid: str, nid: str, request: Request):
        """{"do": "propose", "n"?, "note"?} | {"do": "render", "ids"?, "size"?, "banner"?} | {"do": "choose", "id"}"""
        body = await body_of(request)
        do = body.get("do")
        try:
            if do == "propose":
                return {"concepts": await covers.propose(pid, nid, int(body.get("n") or 3), str(body.get("note") or ""))}
            if do == "render":
                return {"rendering": await covers.render(pid, nid, body.get("ids"), int(body.get("size") or 1024), bool(body.get("banner")))}
            if do == "choose":
                return {"node": covers.choose(pid, nid, str(body.get("id")))}
        except TreeError as error:
            return bad(error, 409)
        return bad(TreeError("do: propose | render | choose"))

    @app.get("/api/projects/{pid}/nodes/{nid}/covers/{name}")
    def cover_file(pid: str, nid: str, name: str):
        import re as _re
        if not _re.fullmatch(r"c[0-9a-f]{8}(-banner)?\.png", name):
            return bad(TreeError("no such cover"), 404)
        try:
            path = studio.store.node_folder(pid, nid) / "covers" / name
        except TreeError as error:
            return bad(error, 404)
        return FileResponse(path, media_type="image/png") if path.is_file() else bad(TreeError("not rendered"), 404)

    @app.get("/api/projects/{pid}/nodes/{nid}/export.{fmt}")
    async def export(pid: str, nid: str, fmt: str, master: str = "natural", start: float = 0.0, length: float = 0.0):
        """The take as MP3 or FLAC with its chosen cover embedded (FLAC fetched from ACE Music, 48 kHz), through a mastering
        preset (gms/mastering.py), optionally only a region (start/length seconds)."""
        if fmt not in ("mp3", "flac"):
            return bad(TreeError("mp3 or flac"), 404)
        try:
            tree = studio.store.load(pid)
            one = tree.get(nid)
            folder = studio.store.node_folder(pid, nid)
        except TreeError as error:
            return bad(error, 404)
        src = folder / "take.flac"  # the lossless 48 kHz master, kept here; the MP3 for sharing is made from it
        if not src.is_file() and one.get("ace") and one["status"] in ("done", "stopped"):
            try:
                await studio.ace.download(one["ace"], "flac", src)
            except AceError:
                pass
        if not src.is_file():
            src = folder / "take.mp3"
        if not src.is_file():
            return bad(TreeError("not made yet"), 404)
        title = one["spec"].get("title") or tree.data["brief"].get("title") or tree.data["title"]
        out = folder / f"export.{fmt}"
        try:
            src = await asyncio.to_thread(prepared_audio, folder, src, master, start, length)
            info = await asyncio.to_thread(embed, src, covers.cover_path(pid, nid), out, title)
            info.update(master=master, region=[start, length] if length else None)
        except Exception as error:  # noqa: BLE001
            return bad(RuntimeError(f"could not write the file: {error}"), 500)
        one.setdefault("exports", {})[fmt] = info
        studio.save(tree)
        safe = "".join(ch for ch in title if ch.isalnum() or ch in " -_")[:60].strip() or "ghost-music"
        return FileResponse(out, media_type="audio/mpeg" if fmt == "mp3" else "audio/flac", filename=f"{safe} ({one['letter']}).{fmt}")

    @app.get("/api/projects/{pid}/nodes/{nid}/video.mp4")
    async def video(pid: str, nid: str, aspect: str = "1:1", start: float = 0.0, length: float = 0.0, zoom: bool = True,
                    clip: float = 0.0, master: str = "natural"):
        """"Save as video": the take over its cover (or a Ghost title card), H.264/AAC, under 5 MB, for a phone's Photos."""
        try:
            tree = studio.store.load(pid)
            one = tree.get(nid)
            folder = studio.store.node_folder(pid, nid)
        except TreeError as error:
            return bad(error, 404)
        src = folder / "take.flac" if (folder / "take.flac").is_file() else folder / "take.mp3"
        if not src.is_file():
            return bad(TreeError("not made yet"), 404)
        if master != "natural":
            src = await asyncio.to_thread(prepared_audio, folder, src, master, 0.0, 0.0)
        title = one["spec"].get("title") or tree.data["brief"].get("title") or tree.data["title"]
        if clip > 0:  # a short clip to share (e.g. the chorus): ``clip`` seconds from the song's middle, faded in and out
            from .videoexport import seconds_of
            total = await asyncio.to_thread(seconds_of, src)
            length = min(float(clip), total)
            start = max(0.0, (total - length) / 2)
        tag = f"{'square' if aspect == '1:1' else 'story'}-{int(start)}-{int(length)}-{master}"
        out = folder / f"video-{tag}.mp4"
        try:
            info = await asyncio.to_thread(make_video, src, covers.cover_path(pid, nid), out, title,
                                           "9:16" if aspect == "9:16" else "1:1", max(0.0, start), length or None, zoom)
        except TooLong as error:
            return bad(error, 409)
        except Exception as error:  # noqa: BLE001
            return bad(RuntimeError(f"could not make the video: {error}"), 500)
        one.setdefault("exports", {})[f"video-{tag}"] = info
        studio.save(tree)
        safe = "".join(ch for ch in title if ch.isalnum() or ch in " -_")[:60].strip() or "ghost-music"
        return FileResponse(out, media_type="video/mp4", filename=f"{safe} ({one['letter']}).mp4",
                            headers={"X-Size": str(info["bytes"])})

    @app.post("/api/projects/{pid}/jam")
    async def jam(pid: str, request: Request):
        """{"prompt", "seconds"?, "upload"? | "node"?, "weight"?}: a Magenta RealTime jam (offline) as a take of its own."""
        body = await body_of(request)
        src = {"upload": body["upload"]} if body.get("upload") else ({"node": body["node"]} if body.get("node") else None)
        try:
            one = await jams.jam(pid, str(body.get("prompt") or "")[:200], max(5.0, min(120.0, float(body.get("seconds") or 30))),
                                 src, float(body.get("weight") or 0.5), str(body.get("drums") or "free"))
        except TreeError as error:
            return bad(error, 409)
        agent.post(pid, "ghost", f"Jamming with Magenta RealTime: \"{one['label']}\". It renders offline here (about real "
                                 "time on this GPU), then joins the tree as a take.", mood="excited")
        return {"node": one}

    @app.post("/api/projects/{pid}/nodes/{nid}/videos")
    async def video_action(pid: str, nid: str, request: Request):
        """{"do": "propose", "n"?} | {"do": "render", "id"}: music-video storyboards and their rendering (Studio queue)."""
        body = await body_of(request)
        try:
            if body.get("do") == "propose":
                return {"boards": await mv.propose(pid, nid, int(body.get("n") or 2))}
            if body.get("do") == "render":
                return {"video": await mv.render(pid, nid, str(body.get("id")))}
            if body.get("do") == "recut":
                return {"video": await mv.recut(pid, nid, str(body.get("id")))}
        except TreeError as error:
            return bad(error, 409)
        return bad(TreeError("do: propose | render | recut"))

    @app.get("/api/projects/{pid}/nodes/{nid}/video/{vid}/music-video.mp4")
    def music_video_file(pid: str, nid: str, vid: str, hq: int = 0):
        import re as _re
        if not _re.fullmatch(r"v[0-9a-f]{8}", vid):
            return bad(TreeError("no such video"), 404)
        try:
            tree = studio.store.load(pid)
            path = studio.store.node_folder(pid, nid) / "video" / vid / ("music-video-hq.mp4" if hq else "music-video.mp4")
        except TreeError as error:
            return bad(error, 404)
        if not path.is_file():
            return bad(TreeError("not rendered"), 404)
        title = tree.get(nid)["spec"].get("title") or tree.data["brief"].get("title") or tree.data["title"]
        safe = "".join(ch for ch in title if ch.isalnum() or ch in " -_")[:60].strip() or "ghost-music"
        return FileResponse(path, media_type="video/mp4", filename=f"{safe} (music video{', high quality' if hq else ''}).mp4")

    # ----- finishing: loudness, mastering presets, waveform peaks, titles (ideas from SoundBot and Remiqora) -----

    @app.get("/api/mastering")
    def mastering_presets():
        return {k: {"label": v["label"], "what": v["what"]} for k, v in mastering.PRESETS.items()}

    def take_audio(pid: str, nid: str) -> Path:
        folder = studio.store.node_folder(pid, nid)
        src = folder / "take.flac" if (folder / "take.flac").is_file() else folder / "take.mp3"
        if not src.is_file():
            raise TreeError("not made yet")
        return src

    @app.get("/api/projects/{pid}/nodes/{nid}/peaks")
    async def take_peaks(pid: str, nid: str):
        try:
            src = take_audio(pid, nid)
        except TreeError as error:
            return bad(error, 404)
        cache = src.parent / "peaks.json"
        if not cache.is_file() or cache.stat().st_mtime < src.stat().st_mtime:
            cache.write_text(json.dumps(await asyncio.to_thread(mastering.peaks, src)))
        return Response(cache.read_text(), media_type="application/json")

    @app.get("/api/projects/{pid}/nodes/{nid}/loudness")
    async def take_loudness(pid: str, nid: str):
        try:
            tree = studio.store.load(pid)
            one = tree.get(nid)
            src = take_audio(pid, nid)
        except TreeError as error:
            return bad(error, 404)
        if not one.get("loudness"):
            one["loudness"] = await asyncio.to_thread(mastering.loudness, src)
            studio.save(tree)
        return one["loudness"]

    @app.post("/api/projects/{pid}/title")
    async def song_title(pid: str, request: Request):
        """{"suggest": true}: the hook (the line that comes back most) and the Ghost's ideas; {"title"}: name the song."""
        body = await body_of(request)
        try:
            tree = studio.store.load(pid)
        except TreeError as error:
            return bad(error, 404)
        if body.get("title"):
            title = " ".join(str(body["title"]).split())[:80]
            tree.data["title"] = title
            tree.data["brief"]["title"] = title
            studio.save(tree)
            return {"title": title}
        at = tree.get(tree.ghost)
        lyrics = (at["spec"] if at["parent"] else tree.data["brief"]).get("lyrics") or ""
        lines = [l.strip(" ,.!?") for l in lyrics.splitlines() if l.strip() and not l.strip().startswith("[")]
        counts = {}
        for l in lines:
            counts[l] = counts.get(l, 0) + 1
        hook = max(counts, key=lambda l: (counts[l], -abs(len(l.split()) - 4)), default="")
        ideas = [hook] if hook and counts.get(hook, 0) > 1 else []
        if brain.mode != "off":
            got = await brain.ask_json("You name songs. Original titles only, never an existing song's title. Reply with JSON only.",
                                       f"Idea: {tree.data['idea']}\nLyrics:\n{lyrics[:1200]}\nSuggest three short song titles (one to five "
                                       "words). Reply as JSON: {\"titles\": [\"...\"]}", 200, 0.9)
            if isinstance(got, dict):
                ideas += [str(t)[:60] for t in got.get("titles") or [] if str(t).strip()][:3]
        return {"ideas": list(dict.fromkeys(i for i in ideas if i)), "hook": hook if counts.get(hook, 0) > 1 else None}

    # ----- real audio into ACE Music (HoppouAI's tokenizer and latent encoder): a sound reference, continuations -----

    @app.post("/api/projects/{pid}/reference")
    async def set_reference(pid: str, request: Request):
        """{"upload"} or {"node"} (a take of this song) as the sound reference of the next takes; {"clear": true} removes it."""
        body = await body_of(request)
        try:
            if body.get("clear"):
                studio.update_brief(pid, reference_tokens="", reference_name="")
                return {"ok": True}
            uid, nid = body.get("upload"), body.get("node")
            text = await audioin.reference(uid=uid, pid=pid if nid else None, nid=nid)
            name = studio.inputs.info(uid)["name"] if uid else f"take {studio.store.load(pid).get(nid).get('letter')}"
            studio.update_brief(pid, reference_tokens=text, reference_name=name)
            agent.post(pid, "ghost", f"{name} is now the sound reference: its loudest 40 seconds go into ACE Music's Reference "
                                     "slot, so the next takes lean toward its sound (instruments, feel). It's a hint, not a copy.",
                       mood="excited")
            return {"ok": True, "tokens": len(text) // 9}
        except (TreeError, KeyError) as error:
            return bad(TreeError(str(error)), 409)

    @app.post("/api/projects/{pid}/continue")
    async def continue_recording(pid: str, request: Request):
        """{"upload"} or {"node"} (a take of this song), {"seconds"}: the recording, then ACE Music continuing it."""
        body = await body_of(request)
        try:
            one = await audioin.continue_recording(pid, uid=body.get("upload"), src_pid=pid if body.get("node") else None,
                                                   src_nid=body.get("node"), seconds=max(10.0, min(240.0, float(body.get("seconds") or 60))))
        except (TreeError, KeyError) as error:
            return bad(TreeError(str(error)), 409)
        agent.post(pid, "ghost", f"Continuing {one['spec']['continue']['name']} by {one['spec']['continue']['seconds']:.0f} s: I read it "
                                 "into ACE Music's own tokens and sound, then let ACE carry on from its end. The join can be "
                                 "audible: the bridge into ACE is a community model.", mood="excited")
        return {"node": one}

    # ----- the Ming tab: images without a song, and the gallery of every image -----

    @app.get("/api/images")
    def images_list():
        return {"items": images.gallery(), "state": covers.available(), "aspects": list(ASPECTS)}

    @app.post("/api/images")
    async def images_make(request: Request):
        body = await body_of(request)
        try:
            return {"items": await images.generate(str(body.get("prompt") or ""), str(body.get("aspect") or "1:1"),
                                                   int(body.get("n") or 1), body.get("seed"))}
        except TreeError as error:
            return bad(error, 409)

    @app.get("/api/images/{iid}/image.png")
    def image_file(iid: str, download: bool = False):
        try:
            path = images.folder(iid) / "image.png"
        except TreeError as error:
            return bad(error, 404)
        if not path.is_file():
            return bad(TreeError("not drawn"), 404)
        return FileResponse(path, media_type="image/png", filename=f"ming-{iid}.png" if download else None)

    @app.post("/api/images/use")
    async def image_use(request: Request):
        """{"image": iid} or {"pid", "nid", "cover"} as the source; {"to_pid", "to_nid"}: the take that gets it as its cover."""
        body = await body_of(request)
        try:
            one = images.use_as_cover(body, str(body["to_pid"]), str(body["to_nid"]))
        except (TreeError, KeyError, subprocess.CalledProcessError) as error:
            return bad(TreeError(str(error)), 409)
        return {"ok": True, "cover": one.get("cover")}

    # ----- the Magenta tab: jams and live recordings without a song -----

    @app.get("/api/magenta")
    def magenta_list():
        return {"items": magenta.list(), "jam": jams.available(), "live": live.state()}

    @app.post("/api/magenta/jam")
    async def magenta_jam(request: Request):
        body = await body_of(request)
        try:
            return {"item": await jams.jam_alone(str(body.get("prompt") or "")[:200], max(5.0, min(120.0, float(body.get("seconds") or 30))),
                                                 str(body.get("drums") or "free"))}
        except TreeError as error:
            return bad(error, 409)

    @app.get("/api/magenta/{mid}/take.mp3")
    def magenta_file(mid: str, download: bool = False):
        try:
            path = magenta.folder(mid) / "take.mp3"
        except TreeError as error:
            return bad(error, 404)
        if not path.is_file():
            return bad(TreeError("not made yet"), 404)
        return FileResponse(path, media_type="audio/mpeg", filename=f"magenta-{mid}.mp3" if download else None)

    @app.post("/api/magenta/{mid}/send")
    async def magenta_send(mid: str, request: Request):
        body = await body_of(request)
        try:
            one = send_to_song(studio, magenta, mid, str(body["pid"]))
        except (TreeError, KeyError) as error:
            return bad(TreeError(str(error)), 409)
        return {"node": one}

    @app.post("/api/live/{what}")
    async def live_action(what: str, request: Request):
        """start | stop | control {type, ...} | record {on} | save {pid, label} | style_take {pid, node, weight}"""
        body = await body_of(request)
        try:
            if what == "start":
                return await live.start()
            if what == "stop":
                await live.stop()
                return live.state()
            if what == "control":
                await live.control(body)
                return {"ok": True}
            if what == "record":
                live.record(bool(body.get("on")))
                return live.state()
            if what == "save":
                return {"saved": await live.save(str(body["pid"]) if body.get("pid") else None, str(body.get("label") or ""))}
            if what == "style_take":
                folder = studio.store.node_folder(str(body["pid"]), str(body["node"]))
                src = folder / "take.flac" if (folder / "take.flac").is_file() else folder / "take.mp3"
                wav = folder / "style-example.wav"
                await asyncio.to_thread(__import__("subprocess").run, ["ffmpeg", "-v", "error", "-y", "-i", str(src), "-t", "30", str(wav)],
                                        capture_output=True, timeout=120)
                await live.control({"type": "style_audio", "path": str(wav), "weight": float(body.get("weight") or 0.6)})
                return {"ok": True}
        except (TreeError, KeyError) as error:
            return bad(error, 409)
        return bad(TreeError("start | stop | control | record | save | style_take"))

    @app.get("/api/live")
    def live_state():
        return live.state()

    @app.get("/api/live/stream")
    async def live_stream(request: Request):
        q: asyncio.Queue = asyncio.Queue()
        live.listeners.add(q)

        async def gen():
            try:
                while not await request.is_disconnected():
                    try:
                        pcm = await asyncio.wait_for(q.get(), 5)
                    except asyncio.TimeoutError:
                        continue
                    if not pcm:
                        break
                    live.last_seen = time.monotonic()
                    yield pcm
            finally:
                live.listeners.discard(q)

        return StreamingResponse(gen(), media_type="application/octet-stream",
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no", "X-Format": "s16le;rate=48000;channels=2"})

    @app.post("/api/uploads")
    async def upload(request: Request):
        name = unquote(request.headers.get("x-filename") or "upload")
        size = int(request.headers.get("content-length") or 0)
        if size > MAX_BYTES:
            return bad(InputError(f"the file is over {MAX_BYTES // (1024 * 1024)} MB"), 413)
        data = bytearray()
        async for chunk in request.stream():
            data.extend(chunk)
            if len(data) > MAX_BYTES:
                return bad(InputError(f"the file is over {MAX_BYTES // (1024 * 1024)} MB"), 413)
        try:
            info = await asyncio.to_thread(studio.inputs.save, name, bytes(data))
        except InputError as error:
            return bad(error, 415)
        pid = request.headers.get("x-project")
        if pid:
            try:
                b = studio.brief(pid)
                studio.update_brief(pid, inputs=list(dict.fromkeys((b.get("inputs") or []) + [info["id"]])))
                agent.post(pid, "you", f"Uploaded {info['name']}", cards=[{"kind": "upload", "upload": info}])
                agent.post(pid, "ghost", upload_line(info), upload_actions(info))
            except TreeError:
                pass
        return info

    @app.get("/api/uploads")
    def uploads():
        return {"uploads": studio.inputs.list()}

    @app.get("/api/uploads/{uid}")
    def upload_info(uid: str):
        try:
            return studio.inputs.info(uid)
        except InputError as error:
            return bad(error, 404)

    @app.get("/api/uploads/{uid}/{name}")
    def upload_file(uid: str, name: str):
        if name not in ("audio.mp3", "score.abc"):
            return bad(InputError("no such file"), 404)
        try:
            path = studio.inputs.folder(uid) / name
        except InputError as error:
            return bad(error, 404)
        if not path.is_file():
            return bad(InputError("no such file"), 404)
        return FileResponse(path, media_type=TYPES.get(path.suffix))

    @app.post("/api/tts")
    async def tts(request: Request):
        body = await body_of(request)
        audio = await voice.speak(str(body.get("text") or "")[:600])
        if audio is None:
            return bad(RuntimeError("no voice engine is up"), 503)
        return Response(audio, media_type="audio/wav", headers={"Cache-Control": "no-store"})

    @app.post("/api/asr_file")
    async def asr_file(request: Request):
        """A recorded voice memo (any audio file, e.g. from a phone's recorder when the page cannot open the microphone
        over plain http): FFmpeg turns it into 16 kHz mono, then Whisper."""
        import subprocess as _sp
        data = await request.body()
        if not data or len(data) > 20 * 1024 * 1024:
            return bad(RuntimeError("empty or over 20 MB"), 413)
        done = await asyncio.to_thread(_sp.run, ["ffmpeg", "-v", "error", "-i", "pipe:0", "-t", "90", "-ac", "1", "-ar", "16000",
                                                 "-f", "f32le", "pipe:1"], input=data, capture_output=True, timeout=120)
        if done.returncode != 0 or not done.stdout:
            return bad(RuntimeError("that recording could not be read"), 415)
        text = await voice.hear(done.stdout)
        if text is None:
            return bad(RuntimeError("no speech recognizer is up"), 503)
        return {"text": text}

    @app.post("/api/asr")
    async def asr(request: Request):
        data = await request.body()
        if len(data) > 16000 * 4 * 60:
            return bad(RuntimeError("too long"), 413)
        text = await voice.hear(data)
        if text is None:
            return bad(RuntimeError("no speech recognizer is up"), 503)
        return {"text": text}

    return app


def prepared_audio(folder: Path, src: Path, master: str, start: float, length: float) -> Path:
    """The take through a mastering preset and/or cut to a region, cached in its folder (the FLAC master is never changed)."""
    out = mastering.master(src, folder / f"master-{master}.wav", master) if master in mastering.PRESETS else src
    if length and length > 0:
        import subprocess as _sp
        cut = folder / f"region-{master}-{int(start * 10)}-{int(length * 10)}.wav"
        _sp.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, start):.2f}", "-t", f"{length:.2f}", "-i", str(out),
                 "-af", f"afade=t=in:d=0.3,afade=t=out:st={max(0.0, length - 0.8):.2f}:d=0.8", str(cut)], capture_output=True, timeout=300, check=True)
        out = cut
    return out


def upload_line(info: dict) -> str:
    if info["kind"] == "midi":
        return (f"{info['name']} became a score: {info['bars']} bars, {info['ace_key']}, {info['bpm']} BPM, "
                f"{info['timesignature']} beats a bar. ACE Music can follow its melody and chords in any style. Use it?")
    bits = [f"{info.get('seconds', 0):.0f} s"]
    if info.get("bpm_estimate"):
        bits.append(f"about {info['bpm_estimate']} BPM")
    if info.get("key_estimate"):
        bits.append(f"maybe {info['key_estimate']}")
    src = " (the sound of the video)" if info.get("extracted_from_video") else ""
    return (f"I've got {info['name']}{src}: {', '.join(bits)} (estimates). I can make a cover of it (SheetSage2 writes down its "
            "melody and chords, ACE Music plays them in your style), continue it (a community encoder reads it into ACE Music's "
            "own tokens and sound, then ACE carries on from its end), use it as a sound reference for new takes, or just match "
            "its tempo, key and length. Or I can listen to it first and describe it: its style, instruments and sections go "
            "into the brief, ready to edit.")


def upload_actions(info: dict) -> list[dict]:
    from .agent import act
    if info["kind"] == "midi":
        return [act("Use it as the melody", "upload:use", upload=info["id"], how="score")]
    return [act("Describe it (the Ghost listens)", "upload:use", upload=info["id"], how="listen"),
            act("Put it in the tree as a take", "upload:use", upload=info["id"], how="take"),
            act("Make a cover of it", "upload:use", upload=info["id"], how="cover"),
            act("Continue it (+1 min)", "upload:use", upload=info["id"], how="continue"),
            act("Use as sound reference", "upload:use", upload=info["id"], how="reference"),
            act("Match its tempo, key and length", "upload:use", upload=info["id"], how="values")]


app = build()
