"""Boo, the Ghost who guides the session: the same walk as Ghost Machine Studio's multiverse (the Ghost proposes, the
person picks, the Ghost moves on and proposes again; any earlier take can be walked back to and branched from), with
a song's steps in front of the first round:

    style_choice   "Shall I propose a style, or do you want to set it yourself?"
    style_pick     two to four style briefs to pick from (or the style panel)
    instruments    an ensemble suggested from the style (accept, change it in the picker, or skip)
    lyrics_choice  "Your own lyrics, mine, or instrumental?"
    lyrics_own     the lyrics editor; the Ghost reviews and only changes them with the person's OK
    lyrics_draft   the Ghost's lyrics, for approval or revision ("make the chorus catchier")
    ready          the brief summed up; "make the first takes"
    listening      takes are made and played; the Ghost offers the next round's directions

Each reply is a line for the chat (and the voice), with buttons (``actions``) and cards (styles, lyrics, directions).
What the person types is read in code first (picks, back, instrumental, "you choose"), then by the brain.
"""

from __future__ import annotations

import re
import subprocess
import time
from pathlib import Path

from . import catalog
from .tree import TreeError
from .writer import SYSTEM, asks_for_existing, style_line

ORD = {"a": 0, "b": 1, "c": 2, "d": 3, "first": 0, "second": 1, "third": 2, "fourth": 3, "1": 0, "2": 1, "3": 2, "4": 3}


def act(label: str, action: str, **payload) -> dict:
    return {"label": label, "action": action, "payload": payload}


LYRICS_CHOICE = [act("I'll write my own", "lyrics:own"), act("You write them", "lyrics:agent"),
                 act("Instrumental, no lyrics", "lyrics:instrumental")]
STYLE_CHOICE = [act("Propose some styles", "style:agent"), act("I'll set the style", "style:custom")]


class Agent:
    def __init__(self, studio, writer, brain) -> None:
        self.studio, self.writer, self.brain = studio, writer, brain
        self.drafts: dict[str, dict] = {}  # pid -> {"styles": [...], "directions": [...], "fixed": str, "revised": str}
        self.say_hook = None  # (pid, line) for the voice

    # ----- the chat on disk -----

    def post(self, pid: str, who: str, text: str, actions=None, cards=None, panel: str | None = None, mood: str = "happy") -> dict:
        line = {"who": who, "text": text, "actions": actions or [], "cards": cards or [], "panel": panel, "mood": mood,
                "at": time.time()}
        lines = self.studio.store.chat(pid)
        lines.append(line)
        self.studio.store.save_chat(pid, lines)
        self.studio.changed(pid)
        if who == "ghost" and self.say_hook:
            self.say_hook(pid, line)
        return line

    def stage(self, pid: str, stage: str) -> None:
        self.studio.update_brief(pid, stage=stage)

    def draft(self, pid: str) -> dict:
        return self.drafts.setdefault(pid, {})

    # ----- the start -----

    def start(self, pid: str) -> dict:
        tree = self.studio.store.load(pid)
        return self.post(pid, "ghost", f"Ooh, \"{tree.data['idea']}\". I can hear it already. First, the sound: shall I propose a "
                                       "few styles, or do you want to set the style yourself?", STYLE_CHOICE, mood="excited")

    # ----- buttons -----

    async def action(self, pid: str, action: str, payload: dict | None = None) -> dict:
        p = payload or {}
        tree = self.studio.store.load(pid)
        brief = tree.data["brief"]
        if action == "style:agent":
            self.post(pid, "you", "Propose some styles")
            return await self.propose_styles(pid, int(p.get("n") or 3), p.get("note") or "")
        if action == "style:custom":
            self.post(pid, "you", "I'll set the style")
            self.studio.update_brief(pid, style_mode="custom", stage="style_custom")
            return self.post(pid, "ghost", "Lovely. The style panel is open: genre, mood, groove, tempo, key, vocal and length. "
                                           "Tempo, key, metre and length are hard controls ACE Music obeys; the rest are hints "
                                           "it usually follows. Press \"Use this style\" when it feels right.", panel="style")
        if action == "style:pick":
            styles = self.draft(pid).get("styles") or []
            i = int(p.get("index", 0))
            if not (0 <= i < len(styles)):
                raise TreeError("no such style option")
            self.post(pid, "you", f"Let's go with {styles[i]['name']}")
            return await self.set_style(pid, styles[i], mode="agent")
        if action == "style:set":
            style = {k: v for k, v in (p.get("style") or {}).items() if v not in (None, "")}
            if not (style.get("genre") or style.get("subgenre")):
                raise TreeError("pick at least a genre")
            self.post(pid, "you", "Use this style: " + style_line(style))
            return await self.set_style(pid, style, mode=brief.get("style_mode") or "custom")
        if action == "instruments:accept":
            ens = self.draft(pid).get("ensemble") or {}
            self.post(pid, "you", "Sounds good")
            return self.set_instruments(pid, ens)
        if action == "instruments:custom":
            self.post(pid, "you", "Let me pick the instruments")
            return self.post(pid, "ghost", "The instrument picker is open: toggle whole groups, pick single instruments, start "
                                           "from an ensemble, or exclude a group (\"no drums\"). Instruments are hints in "
                                           "ACE Music's description, so they steer the sound rather than lock it.",
                             panel="instruments")
        if action == "instruments:set":
            self.post(pid, "you", "Use these instruments: " + (catalog.instrument_text(p.get("instruments")) or "free"))
            return self.set_instruments(pid, p.get("instruments") or {})
        if action == "instruments:skip":
            self.post(pid, "you", "Let ACE Music choose the instruments")
            return self.set_instruments(pid, {})
        if action == "lyrics:own":
            self.post(pid, "you", "I'll write my own lyrics")
            self.studio.update_brief(pid, lyrics_mode="own", instrumental=False, stage="lyrics_own")
            return self.post(pid, "ghost", "Paste or type them in the lyrics editor. Section tags like [Verse 1] and [Chorus] help "
                                           "ACE Music shape the song. I'll read them through and suggest fixes, but I won't "
                                           "change a word without your OK.", panel="lyrics")
        if action == "lyrics:agent":
            self.post(pid, "you", "You write the lyrics")
            return await self.write_lyrics(pid, p.get("note") or "")
        if action == "lyrics:instrumental":
            self.post(pid, "you", "Instrumental, no lyrics")
            self.studio.update_brief(pid, lyrics_mode="instrumental", instrumental=True, lyrics="")
            return self.ready(pid)
        if action == "lyrics:submit":
            text = str(p.get("lyrics") or "").strip()
            if not text:
                raise TreeError("the lyrics are empty")
            if asks_for_existing(text) or len(text) > 3800:
                raise TreeError("these lyrics are too long for ACE Music (3,800 characters with the description)" if len(text) > 3800
                                else "that reads like a request for an existing song")
            self.studio.update_brief(pid, lyrics=text, lyrics_mode=brief.get("lyrics_mode") or "own", instrumental=False)
            self.post(pid, "you", "Here are my lyrics.", cards=[{"kind": "lyrics", "text": text}])
            return await self.review(pid, text)
        if action == "lyrics:apply":
            fixed = self.draft(pid).get("fixed")
            if not fixed:
                raise TreeError("there is nothing to apply")
            self.studio.update_brief(pid, lyrics=fixed)
            self.post(pid, "you", "Yes, apply your fixes")
            self.draft(pid).pop("fixed", None)
            return self.ready(pid, "Applied. ")
        if action == "lyrics:keep":
            self.post(pid, "you", "Keep them as they are")
            self.draft(pid).pop("fixed", None)
            return self.ready(pid)
        if action == "lyrics:approve":
            text = str(p.get("lyrics") or self.draft(pid).get("lyrics") or brief.get("lyrics") or "")
            self.studio.update_brief(pid, lyrics=text, instrumental=False)
            self.post(pid, "you", "The lyrics are good")
            return self.ready(pid)
        if action == "lyrics:revise":
            return await self.revise(pid, str(p.get("ask") or "make the chorus catchier"))
        if action == "make:first":
            if "abc" in p:  # a score first (editable, keeps the melody across branches) or straight to the music (faster)
                self.studio.update_brief(pid, abc=bool(p["abc"]))
            return await self.first_round(pid, int(p.get("n") or 3))
        if action == "make:round":
            return await self.make_round(pid, p.get("directions"))
        if action == "make:ideas":
            return await self.propose_next(pid, str(p.get("note") or ""))
        if action == "pick":
            return await self.pick(pid, str(p["node"]))
        if action == "back":
            return self.back(pid, str(p["node"]))
        if action == "branch":
            return await self.branch(pid, dict(p))
        if action == "upload:use":
            return await self.use_upload(pid, str(p.get("upload")), str(p.get("how") or "values"))
        raise TreeError(f"no action {action!r}")

    # ----- the steps -----

    async def propose_styles(self, pid: str, n: int = 3, note: str = "") -> dict:
        tree = self.studio.store.load(pid)
        extra = ""
        for uid in tree.data["brief"].get("inputs") or []:
            try:
                info = self.studio.inputs.info(uid)
            except Exception:  # noqa: BLE001
                continue
            if info.get("bpm_estimate") or info.get("bpm"):
                extra += f"A reference the person uploaded runs at about {info.get('bpm') or info.get('bpm_estimate')} BPM in " \
                         f"{info.get('ace_key') or info.get('key_estimate')}. "
        if note:
            extra += f"The person adds: {note}"
        self.stage(pid, "style_pick")
        styles = await self.writer.styles(tree.data["idea"], max(2, min(4, n)), extra, seed=len(self.studio.store.chat(pid)))
        self.draft(pid)["styles"] = styles
        cards = [{"kind": "style", "index": i, "style": s} for i, s in enumerate(styles)]
        actions = [act(f"Pick {chr(65 + i)}: {s['name']}", "style:pick", index=i) for i, s in enumerate(styles)]
        actions += [act("Other ideas", "style:agent"), act("I'll set it myself", "style:custom")]
        src = "" if styles and styles[0].get("source") == "brain" else " (my brain is resting, so these are my built-in favourites)"
        return self.post(pid, "ghost", f"Here are {len(styles)} directions{src}. Pick one, tweak it in the style panel, or ask "
                                       "for others.", actions, cards, mood="curious")

    async def set_style(self, pid: str, style: dict, mode: str) -> dict:
        style = dict(style)
        self.studio.update_brief(pid, style=style, style_mode=mode, stage="instruments")
        ens = await self.writer.ensemble(style)
        self.draft(pid)["ensemble"] = ens
        text = catalog.instrument_text(ens) or "whatever fits"
        return self.post(pid, "ghost", f"{style.get('name') or style_line(style)} it is. For the band I'd suggest: {text}. "
                                       + (ens.get("why") or ""),
                         [act("Sounds good", "instruments:accept"), act("Let me pick", "instruments:custom"),
                          act("Let ACE choose", "instruments:skip")], [{"kind": "ensemble", "instruments": ens}])

    def set_instruments(self, pid: str, inst: dict) -> dict:
        self.studio.update_brief(pid, instruments=inst, stage="lyrics_choice")
        tree = self.studio.store.load(pid)
        if tree.data["brief"].get("lyrics"):
            return self.ready(pid, "Got it. ")
        return self.post(pid, "ghost", "Now the words. Do you want to write your own lyrics, have me write them, or keep it "
                                       "instrumental?", LYRICS_CHOICE)

    async def write_lyrics(self, pid: str, note: str = "") -> dict:
        tree = self.studio.store.load(pid)
        b = tree.data["brief"]
        style = b.get("style") or {}
        self.studio.update_brief(pid, lyrics_mode="agent", instrumental=False, stage="lyrics_draft")
        got = await self.writer.lyrics(tree.data["idea"], style, language=style.get("language") or "English",
                                       structure=b.get("structure") or "verse-chorus", seconds=int(style.get("duration") or 120),
                                       note=note)
        self.draft(pid)["lyrics"] = got["lyrics"]
        self.studio.update_brief(pid, lyrics=got["lyrics"], title=got.get("title") or b.get("title"))
        src = "" if got["source"] == "brain" else " (simple ones: my brain isn't answering right now)"
        return self.post(pid, "ghost", f"Here's a draft{src}" + (f", called \"{got['title']}\"" if got.get("title") else "") +
                         ". Edit anything in the editor, ask me to change something (\"make the chorus catchier\"), or approve it.",
                         [act("Approve", "lyrics:approve"), act("Make the chorus catchier", "lyrics:revise", ask="make the chorus catchier"),
                          act("Write another", "lyrics:agent")],
                         [{"kind": "lyrics", "text": got["lyrics"], "editable": True}], panel="lyrics")

    async def review(self, pid: str, text: str) -> dict:
        tree = self.studio.store.load(pid)
        self.stage(pid, "lyrics_review")
        r = await self.writer.review(text, tree.data["brief"].get("style") or {})
        if r.get("fixed"):
            self.draft(pid)["fixed"] = r["fixed"]
        notes = r.get("notes") or []
        if not notes and not r.get("fixed"):
            return self.ready(pid, "These sing well. ")
        cards = [{"kind": "notes", "notes": notes}]
        actions = [act("Keep mine as they are", "lyrics:keep")]
        if r.get("fixed"):
            cards.append({"kind": "lyrics", "text": r["fixed"], "label": "with my suggested fixes"})
            actions.insert(0, act("Apply your fixes", "lyrics:apply"))
        return self.post(pid, "ghost", "I read them through. A few suggestions; nothing changes unless you say so.", actions, cards,
                         mood="thinking")

    async def revise(self, pid: str, ask: str) -> dict:
        tree = self.studio.store.load(pid)
        b = tree.data["brief"]
        current = b.get("lyrics") or self.draft(pid).get("lyrics") or ""
        self.post(pid, "you", ask)
        if not current:
            return await self.write_lyrics(pid, ask)
        got = await self.writer.revise(current, b.get("style") or {}, ask)
        if not got:
            return self.post(pid, "ghost", "My brain isn't answering, so I can't rewrite them right now. You can edit them in the "
                                           "editor yourself.", panel="lyrics", mood="concerned")
        if b.get("lyrics_mode") == "own":  # the person's own words: a proposal, applied only with their OK
            self.draft(pid)["fixed"] = got["lyrics"]
            return self.post(pid, "ghost", f"Here's my suggestion: {got['changed']} Apply it?",
                             [act("Apply it", "lyrics:apply"), act("Keep mine", "lyrics:keep")],
                             [{"kind": "lyrics", "text": got["lyrics"], "label": "suggested"}])
        self.draft(pid)["lyrics"] = got["lyrics"]
        self.studio.update_brief(pid, lyrics=got["lyrics"])
        return self.post(pid, "ghost", f"Done: {got['changed']} Approve, or ask for more changes.",
                         [act("Approve", "lyrics:approve"), act("Another change…", "lyrics:revise", ask="make the verses more vivid")],
                         [{"kind": "lyrics", "text": got["lyrics"], "editable": True}], panel="lyrics")

    def summary(self, pid: str) -> str:
        b = self.studio.store.load(pid).data["brief"]
        bits = [style_line(b.get("style") or {})]
        it = catalog.instrument_text(b.get("instruments"))
        if it:
            bits.append(it.lower())
        bits.append("instrumental" if b.get("instrumental") else ("your lyrics" if b.get("lyrics_mode") == "own" else "lyrics ready"))
        if b.get("score"):
            bits.append("following your uploaded score")
        if b.get("reference_name"):
            bits.append(f"sound reference: {b['reference_name']}")
        return "; ".join(bits)

    def ready(self, pid: str, lead: str = "") -> dict:
        b = self.studio.store.load(pid).data["brief"]
        style = dict(b.get("style") or {})
        if not b.get("instrumental") and b.get("lyrics") and "instrumental" in str(style.get("vocal") or "").lower():
            style["vocal"] = "lead vocal"  # words to sing: the style's "instrumental" would contradict them
            self.studio.update_brief(pid, style=style)
            lead += "Since there are lyrics now, I switched the style's voice from instrumental to a lead vocal. "
        if b.get("instrumental") and style.get("vocal") and "instrumental" not in str(style["vocal"]).lower():
            style["vocal"] = "instrumental (no vocals)"
            self.studio.update_brief(pid, style=style)
        self.stage(pid, "ready")
        return self.post(pid, "ghost", f"{lead}Here's the brief: {self.summary(pid)}. Shall I make the first takes? I'll make a few "
                                       "versions, each a little different, and play the first one while the others render. "
                                       "Each writes its score first (about 20 s per minute of song) so you can edit it and keep "
                                       "the melody in later branches; fast takes skip it.",
                         [act("Make 3 takes", "make:first", n=3), act("Make 4 takes", "make:first", n=4),
                          act("Just one", "make:first", n=1),
                          act("3 fast takes (no score)", "make:first", n=3, abc=False)], mood="excited")

    async def first_round(self, pid: str, n: int) -> dict:
        n = max(1, min(4, n))
        tree = self.studio.store.load(pid)
        self.post(pid, "you", f"Make {n} take{'s' if n > 1 else ''}")
        directions = [{"kind": "seed", "label": "As briefed", "why": "the brief exactly"}]
        if n > 1:
            directions.append({"kind": "seed", "label": "As briefed, another performance", "why": "same brief, a different seed"})
        if n > 2:
            extra = await self.writer.variants(tree.data["idea"], self.studio.base_spec(tree), n - 2, seed=n)
            directions += [d for d in extra if d["kind"] not in ("ending", "seed")][: n - 2]
            while len(directions) < n:
                directions.append({"kind": "seed", "label": f"Another performance ({len(directions) + 1})"})
        added = await self.studio.round(pid, directions[:n])
        self.stage(pid, "listening")
        names = ", ".join(f"{o['letter']}: {o['label']}" for o in added)
        return self.post(pid, "ghost", f"On it! {names}. The first one plays as soon as its music starts; the others wait their "
                                       "turn on the GPU. Pick the one you like best and we'll go on from there.",
                         [act(f"Pick {o['letter']}", "pick", node=o["id"]) for o in added], mood="excited")

    async def pick(self, pid: str, nid: str) -> dict:
        tree = self.studio.store.load(pid)
        one = tree.get(nid)
        self.post(pid, "you", f"Take {one['letter'] or ''}: {one['label']}")
        self.studio.choose(pid, nid)
        if one["status"] != "done":
            return self.post(pid, "ghost", f"Take {one['letter']} it is. It's still being made; I'll offer the next directions once "
                                           "it's finished.", mood="happy")
        return await self.propose_next(pid)

    async def propose_next(self, pid: str, note: str = "") -> dict:
        tree = self.studio.store.load(pid)
        at = tree.get(tree.ghost)
        if not at["parent"]:
            return self.ready(pid)
        directions = await self.writer.variants(tree.data["idea"], at["spec"], 3, note, seed=len(tree.data["nodes"]))
        self.draft(pid)["directions"] = directions
        cards = [{"kind": "direction", "index": i, "direction": d} for i, d in enumerate(directions)]
        return self.post(pid, "ghost", f"From take {at['letter']}, here's where we could go next. I can make all of these as the "
                                       "next round, or you can branch your own way: a new style, other instruments, edited lyrics "
                                       "or an edited score.",
                         [act("Make all of these", "make:round"), act("Other ideas", "make:ideas")], cards, mood="curious")

    async def make_round(self, pid: str, directions=None) -> dict:
        tree = self.studio.store.load(pid)
        ds = directions or self.draft(pid).get("directions") or []
        if not ds:
            return await self.propose_next(pid)
        self.post(pid, "you", "Make these: " + "; ".join(d.get("label", d.get("kind", "")) for d in ds))
        added = await self.studio.round(pid, ds, at=tree.ghost)
        self.stage(pid, "listening")
        return self.post(pid, "ghost", "Rendering " + ", ".join(f"{o['letter']}: {o['label']}" for o in added) + ".",
                         [act(f"Pick {o['letter']}", "pick", node=o["id"]) for o in added])

    def back(self, pid: str, nid: str) -> dict:
        tree = self.studio.store.load(pid)
        one = tree.get(nid)
        self.studio.goto(pid, nid)
        where = "the brief" if not one["parent"] else f"take {one['letter']} ({one['label']})"
        acts = [act("Ideas from here", "make:ideas")] if one["parent"] else [act("Make new first takes", "make:first", n=3)]
        return self.post(pid, "you" if False else "ghost", f"Back at {where}. Everything after it stays in the tree; branch from "
                                                            "here however you like.", acts)

    async def branch(self, pid: str, d: dict) -> dict:
        """A custom branch from the Ghost's take: {kind: edit|style|instruments|lyrics|score|ending|seed, label, ...}."""
        tree = self.studio.store.load(pid)
        if not tree.get(tree.ghost)["parent"]:
            raise TreeError("make the first takes first; branches grow from a take")
        d.setdefault("label", {"style": "Same song, different style", "instruments": "Same song, different instruments",
                               "lyrics": "Edited lyrics", "score": "Edited score", "ending": "Keep the start, new ending",
                               "seed": "Another performance", "edit": "Your edit"}.get(d.get("kind"), "Your branch"))
        self.post(pid, "you", d["label"])
        added = await self.studio.round(pid, [d], at=tree.ghost, same_round=True)
        return self.post(pid, "ghost", f"Branching: {added[0]['letter']}: {added[0]['label']}. It joins the queue.",
                         [act(f"Pick {added[0]['letter']}", "pick", node=added[0]["id"])])

    def upload_take(self, pid: str, uid: str) -> dict:
        """An uploaded recording as a take in the tree (its own audio, not an ACE render), so covers, music videos, the
        waveform and downloads work on it. Its spec is the brief (with what the Ghost heard, if it listened), its plan says
        what is known: the measured tempo and key, and the heard caption."""
        info = self.studio.inputs.info(uid)
        folder = self.studio.inputs.folder(uid)
        tree = self.studio.store.load(pid)
        b = tree.data["brief"]
        name = Path(info["name"]).stem
        spec = self.studio.base_spec(tree)
        spec.update(title=b.get("title") or name, upload=uid)
        seconds = float(info.get("seconds") or 0)
        one = tree.add_options(tree.ghost, [{"label": name, "change": "upload", "why": "your recording, as it is", "spec": spec}],
                               same_round=True)[0]
        nf = self.studio.store.node_folder(pid, one["id"])
        src = folder / "audio.wav" if (folder / "audio.wav").is_file() else next(folder.glob("original.*"))
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-ar", "48000", "-ac", "2", str(nf / "take.flac")], check=True, timeout=600)
        orig = next(iter(sorted(folder.glob("original.mp3"))), None)
        if orig is not None:  # the upload's own MP3, untouched
            (nf / "take.mp3").write_bytes(orig.read_bytes())
        else:
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(nf / "take.flac"), "-b:a", "256k", str(nf / "take.mp3")], check=True, timeout=600)
        heard = b.get("heard") or {}
        tree.set(one["id"], status="done", files={"mp3": "take.mp3"}, progress={"audio_end": int(seconds * 48000)},
                 timings={"audio_s": round(seconds, 1)},
                 plan={"caption": heard.get("caption") or b.get("free") or f"Your recording {info['name']}",
                       "bpm": (spec.get("style") or {}).get("bpm") or info.get("bpm_estimate") or "free",
                       "keyscale": (spec.get("style") or {}).get("keyscale") or info.get("key_estimate") or "free",
                       "timesignature": "", "duration": round(seconds, 1)})
        self.studio.save(tree)
        return tree.get(one["id"])

    async def use_upload(self, pid: str, uid: str, how: str) -> dict:
        info = self.studio.inputs.info(uid)
        tree = self.studio.store.load(pid)
        b = tree.data["brief"]
        inputs = list(dict.fromkeys((b.get("inputs") or []) + [uid]))
        if how == "score":
            if info["kind"] != "midi":
                raise TreeError("only a MIDI upload becomes a score here")
            style = dict(b.get("style") or {})
            style.update(bpm=info["bpm"], timesignature=info["timesignature"])
            self.studio.update_brief(pid, score=info["abc"], inputs=inputs, style=style)
            self.post(pid, "you", f"Use {info['name']} as the melody")
            return self.post(pid, "ghost", f"{info['name']} is now the score: {info['bars']} bars in {info['ace_key']} at "
                                           f"{info['bpm']} BPM. ACE Music will follow its melody and chords and dress it in your "
                                           "style. (Its tempo, key and metre go into the plan.)", mood="excited")
        if how == "values":
            style = dict(b.get("style") or {})
            if info.get("bpm_estimate"):
                style["bpm"] = info["bpm_estimate"]
            if info.get("key_estimate"):
                style["keyscale"] = info["key_estimate"]
            if info.get("seconds"):
                style["duration"] = min(600, round(info["seconds"]))
            self.studio.update_brief(pid, style=style, inputs=inputs)
            self.post(pid, "you", f"Match {info['name']}'s tempo, key and length")
            listener = getattr(self, "listener", None)
            can = listener.available() if listener is not None else {"ok": False, "why": None}
            return self.post(pid, "ghost", f"Matched: about {style.get('bpm')} BPM, {style.get('keyscale')}, "
                                           f"{style.get('duration')} s. These are estimates from the audio, so check them in the "
                                           "style panel. " + ("To fill in its style too, I can listen to it (Describe it)." if can["ok"]
                                                              else f"Listening is not available here: {can.get('why') or 'no listening model'}."),
                             [act("Describe it (the Ghost listens)", "upload:use", upload=uid, how="listen")] if can["ok"] else [])
        if how == "take":
            if info["kind"] == "midi":
                raise TreeError("a MIDI file becomes a score, not a take")
            self.post(pid, "you", f"Put {info['name']} in the tree as a take")
            one = self.upload_take(pid, uid)
            return self.post(pid, "ghost", f"{info['name']} is take {one['letter']} now, as it is: its own sound, untouched. Everything "
                                           "a take has works on it: covers, a music video, the waveform, downloads, comparing, and "
                                           "branching from it (a branch is a new ACE take).",
                             [act(f"Pick {one['letter']}", "pick", node=one["id"])], mood="excited")
        if how == "listen":
            listener = getattr(self, "listener", None)
            if info["kind"] == "midi" or listener is None:
                raise TreeError("only a recording can be listened to")
            self.post(pid, "you", f"Listen to {info['name']} and describe it")
            self.post(pid, "ghost", f"Listening to {info['name']}…", mood="thinking")
            folder = self.studio.inputs.folder(uid)
            src = folder / "audio.wav" if (folder / "audio.wav").is_file() else folder / "audio.mp3"
            heard = await listener.hear(src, folder)
            got = await listener.brief_from(heard, info.get("bpm_estimate"))
            style = dict(b.get("style") or {})
            if info.get("bpm_estimate") and not style.get("bpm"):
                style["bpm"] = info["bpm_estimate"]
            if info.get("key_estimate") and not style.get("keyscale"):
                style["keyscale"] = info["key_estimate"]
            self.studio.update_brief(pid, style=style, inputs=inputs)
            listener.apply(pid, got)
            s = got["style"]
            said = ", ".join(x for x in [", ".join(v for v in [s.get("genre"), s.get("subgenre")] if v), s.get("vocal"), s.get("mood")] if x)
            notes = [f"{x['name']}: {x['note']}" for x in got["sections"] if x.get("note")]
            cards = [{"kind": "notes", "notes": [f"Heard ({heard['model']}, {heard['seconds']:.0f} s): " + heard["text"][:900]]},
                     {"kind": "notes", "notes": ["ACE caption: " + got["caption"]] + (["Instruments: " + ", ".join(got["instruments"])] if got["instruments"] else [])
                      + (["Sections: " + "; ".join(notes)] if notes else [])}]
            return self.post(pid, "ghost", f"Here's what I hear in {info['name']}: {said or 'see below'}. I've put it into the brief: the style, "
                                           "the instruments, a caption in ACE Music's own words (the style panel's description field) and a note "
                                           "for each section of the lyrics. All of it is editable. ACE Music still makes the music; this "
                                           "only sets the words it reads.",
                             [act("Make 3 takes", "make:first", n=3), act("Also use it as the sound reference", "upload:use", upload=uid, how="reference"),
                              act("Make a cover of it", "upload:use", upload=uid, how="cover")],
                             cards, mood="excited")
        if how in ("reference", "continue"):
            audioin = getattr(self, "audioin", None)
            if info["kind"] == "midi" or audioin is None:
                raise TreeError("only a recording can be a sound reference or be continued")
            if how == "reference":
                self.post(pid, "you", f"Use {info['name']} as the sound reference")
                text = await audioin.reference(uid=uid)
                self.studio.update_brief(pid, reference_tokens=text, reference_name=info["name"], inputs=inputs)
                return self.post(pid, "ghost", f"{info['name']} is the sound reference now: its loudest 40 seconds, read into ACE Music's "
                                               "own music tokens, go into the Reference slot of every next take. It nudges the sound "
                                               "(instruments, feel); your style words still lead.", mood="excited")
            self.post(pid, "you", f"Continue {info['name']}")
            one = await audioin.continue_recording(pid, uid=uid, seconds=60)
            return self.post(pid, "ghost", f"Continuing {info['name']} by a minute: ACE Music gets the recording as the part already "
                                           "written and carries on from its end. The join may be audible: the way in is a community model.",
                             [act(f"Pick {one['letter']}", "pick", node=one["id"])], mood="excited")
        if how == "cover":
            if info["kind"] == "midi":
                return await self.use_upload(pid, uid, "score")
            if not await self.studio.ace.cover_ready():
                return self.post(pid, "ghost", "A cover of a recording needs SheetSage2, the transcriber ACE Music uses to turn "
                                               "audio into a score, and ACE Music says it isn't ready right now. I can match the "
                                               "recording's tempo, key and length instead.",
                                 [act("Match tempo, key and length", "upload:use", upload=uid, how="values")], mood="concerned")
            self.post(pid, "you", f"Make a cover of {info['name']}")
            if not info.get("abc"):
                self.post(pid, "ghost", f"Listening to {info['name']} with SheetSage2 to write down its melody and chords. This "
                                        "takes a little while…", mood="thinking")
                folder = self.studio.inputs.folder(uid)
                src = folder / "audio.mp3" if (folder / "audio.mp3").is_file() else folder / "audio.wav"  # small: ACE keeps a copy
                t0 = time.monotonic()
                song = await self.studio.ace.upload_song(src, info["name"])
                sid = song.get("id") or (song.get("song") or {}).get("id")
                got = await self.studio.ace.score(sid)
                info.update(ace_song=sid, abc=got.get("abc"), abc_source=got.get("source"), transcribe_s=round(time.monotonic() - t0, 1))
                (folder / "score.abc").write_text(info["abc"] or "")
                (folder / "info.json").write_text(__import__("json").dumps(info, indent=1))
            style = dict(b.get("style") or {})
            if info.get("seconds"):
                style["duration"] = min(600, round(info["seconds"]))  # a cover is as long as the original
            style.pop("bpm", None)
            style.pop("keyscale", None)  # the score's own tempo and key go into the plan
            self.studio.update_brief(pid, score=info["abc"], inputs=inputs, style=style, cover_of=uid)
            ref_note = ""
            audioin = getattr(self, "audioin", None)
            if audioin is not None and audioin.available()["ok"]:
                try:  # HoppouAI: the recording's tokens in the Reference slot beside the score make covers much closer
                    text = await audioin.reference(uid=uid)
                    self.studio.update_brief(pid, reference_tokens=text, reference_name=info["name"])
                    ref_note = " Its sound also goes into ACE Music's Reference slot (its loudest 40 s), which keeps the cover closer to it."
                except TreeError:
                    pass
            bars = (info["abc"] or "").count("|")
            return self.post(pid, "ghost", f"Got it: SheetSage2 transcribed {info['name']} into a score (about {bars} bars, "
                                           f"{info.get('transcribe_s', 0):.0f} s). The cover will follow its melody and chords for "
                                           f"{style.get('duration')} s; the style, voice and instruments come from your brief. "
                                           "Check the transcription by ear: its mistakes carry into the cover." + ref_note,
                             cards=[{"kind": "lyrics", "text": (info["abc"] or "")[:1500], "label": "the transcribed score (ABC)"}],
                             mood="excited")
        raise TreeError(f"no use {how!r}")

    # ----- what the person types -----

    async def chat(self, pid: str, text: str) -> dict:
        text = (text or "").strip()
        if not text:
            raise TreeError("say something")
        tree = self.studio.store.load(pid)
        b = tree.data["brief"]
        stage = b.get("stage")
        low = text.lower()
        if asks_for_existing(text):
            self.post(pid, "you", text)
            return self.post(pid, "ghost", "I can't use an existing song's lyrics or a real artist's voice, but I'd love to write "
                                           "you something original in that spirit: tell me the feeling, the era or the genre.",
                             [act("Write original lyrics", "lyrics:agent")], mood="concerned")
        # picks and walking, in code
        options = [o for o in tree.options() if not o.get("hidden")]
        m = re.search(r"\b(?:take|pick|choose|option|go with|i like)\s+(?:take\s+)?([a-d]|first|second|third|fourth)\b", low)
        if m and options and stage == "listening":
            i = ORD.get(m.group(1), -1)
            if 0 <= i < len(options):
                return await self.pick(pid, options[i]["id"])
        if re.search(r"\bgo back\b|\bback to (?:the )?(?:start|brief|beginning)\b", low):
            self.post(pid, "you", text)
            path = tree.active_path()
            target = path[0] if re.search(r"start|brief|beginning", low) or len(path) < 2 else path[-2]
            return self.back(pid, target)
        if re.search(r"\binstrumental\b|\bno (?:lyrics|vocals|words)\b", low) and stage in ("lyrics_choice", "lyrics_own", "lyrics_draft", "ready", "instruments"):
            return await self.action(pid, "lyrics:instrumental")
        if stage in ("style_choice",) and re.search(r"\byou (?:choose|pick|propose|decide|suggest)\b|\bpropose\b|\bsurprise me\b|\bsuggest\b", low):
            return await self.action(pid, "style:agent")
        if stage in ("style_choice",) and re.search(r"\b(?:i'?ll|i will|let me|myself)\b.*\b(?:style|set|choose|pick)\b|\bmyself\b", low):
            return await self.action(pid, "style:custom")
        if stage == "lyrics_choice" and re.search(r"\byou (?:write|do)\b|\bwrite (?:them|the lyrics|some lyrics)\b", low):
            return await self.action(pid, "lyrics:agent")
        if stage == "lyrics_choice" and re.search(r"\bmy own\b|\bi'?ll write\b|\bi have (?:some )?lyrics\b", low):
            return await self.action(pid, "lyrics:own")
        if stage in ("lyrics_draft", "lyrics_review") and re.search(r"\b(?:make|change|rewrite|translate|shorter|longer|catchier|add|remove|more)\b", low):
            return await self.revise(pid, text)
        if stage == "style_pick" and re.search(r"\bother|different|more\b", low):
            self.post(pid, "you", text)
            return await self.propose_styles(pid, 3, text)
        if stage == "ready" and re.search(r"\b(?:go|make|yes|generate|let'?s|do it|start)\b", low):
            m = re.search(r"\b(one|two|three|four|1|2|3|4)\b", low)
            n = {"one": 1, "two": 2, "three": 3, "four": 4}.get(m.group(1), int(m.group(1)) if m and m.group(1).isdigit() else 3) if m else 3
            return await self.action(pid, "make:first", {"n": n})
        if stage == "listening" and re.search(r"\b(?:next|ideas|what now|where next|directions|more options)\b", low):
            self.post(pid, "you", text)
            return await self.propose_next(pid, text)
        if re.search(r"\b(?:cover art|album cover|artwork|a cover image|cover for (?:it|this|the song))\b", low) and getattr(self, "covers", None):
            self.post(pid, "you", text)
            at = tree.get(tree.ghost)
            if not at["parent"] or at["status"] != "done":
                return self.post(pid, "ghost", "Pick a finished take first; its cover belongs to it.")
            concepts = await self.covers.propose(pid, at["id"], 3, text)
            avail = self.covers.available()
            return self.post(pid, "ghost", "Here are cover ideas for take " + at["letter"] + ": " + "; ".join(c["name"] for c in concepts) +
                             (". Open the take to render them." if avail["ok"] else ". Rendering needs the Ming-Image weights, which aren't downloaded yet."),
                             cards=[{"kind": "notes", "notes": [f"{c['name']}: {c['visual']}" for c in concepts]}])
        if re.search(r"\b(?:live mode|jam|magenta|accompan)", low) and getattr(self, "jams", None):
            self.post(pid, "you", text)
            return self.post(pid, "ghost", "Live mode plays music as it goes with Magenta RealTime 2: you steer it with the notes "
                                           "you hold (the on-screen keys, your keyboard's A to K, or a MIDI keyboard), a style in "
                                           "words or the sound of a take, and a drums switch, and it answers in about half a second. "
                                           "It can't accompany a microphone here: the audio-to-audio model is too slow on this GPU. "
                                           "Record a bit and save it into the tree as a take. Press \"Live\" to start, or "
                                           "\"Magenta jam\" for a longer render.", mood="excited")
        # everything else: the brain answers in Boo's voice, knowing the stage
        self.post(pid, "you", text)
        said = await self.brain.complete([
            {"role": "system", "content": SYSTEM.replace("Reply with JSON only, no markdown.", "") +
             " Answer in one to three short spoken sentences, plain words, no lists, no markdown, no emoji."},
            {"role": "user", "content": f"The song idea: {tree.data['idea']}. Where we are: {stage}. The brief so far: "
                                        f"{self.summary(pid)}. The person says: {text}"}], max_tokens=180, temperature=0.8) if self.brain else ""
        if not said:
            said = {"style_choice": "Shall I propose some styles, or will you set it yourself?",
                    "lyrics_choice": "Your own lyrics, mine, or instrumental?",
                    "ready": "Ready when you are: shall I make the first takes?",
                    "listening": "Listen to the takes and pick one; then I'll offer where to go next."}.get(stage, "I'm here! What next?")
        follow = {"style_choice": STYLE_CHOICE, "lyrics_choice": LYRICS_CHOICE}.get(stage, [])
        return self.post(pid, "ghost", said, follow)

    def on_take(self, pid: str, one: dict) -> None:
        """A take finished (or failed): one short line, and the next directions once the Ghost's own take is done."""
        try:
            tree = self.studio.store.load(pid)
        except TreeError:
            return
        if one["status"] == "failed":
            self.post(pid, "ghost", f"Take {one['letter']} didn't make it: {one.get('error') or 'ACE Music failed'}.",
                      [act("Try again", "retry", node=one["id"])], mood="concerned")
            return
        t = one.get("timings") or {}
        self.post(pid, "ghost", f"Take {one['letter']} is done: {t.get('audio_s', 0):.0f} s of music in {t.get('total_s', 0):.0f} s.",
                  [act(f"Pick {one['letter']}", "pick", node=one["id"])] if one["id"] != tree.ghost else [], mood="happy")
        if one["id"] == tree.ghost:
            self.studio.spawn(self.propose_next(pid))
