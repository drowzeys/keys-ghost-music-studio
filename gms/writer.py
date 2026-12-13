"""The Ghost's music writing: style briefs, lyrics (new, revised, reviewed), instrument ensembles and the creative
directions of a round of variants. Each question goes to the brain (gms/brain.py) with a JSON answer asked for; when
there is no brain or no usable answer, a plain fallback writes it, so the session always moves.

Rules every prompt carries: original words only (never an existing song's lyrics), no real artist's name or voice
(genres and eras are fine), and ACE Music's own lyric format (section tags in square brackets, an optional
arrangement note after a dash, background vocals in parentheses).
"""

from __future__ import annotations

import random
import re

from . import catalog

SYSTEM = ("You are Boo, the Ghost of Ghost Music Studio: a warm, playful little ghost who is also a sharp music producer. "
          "You help a person make a song with ACE Music V1 Flash, a local song model. You write only original material: "
          "never the lyrics of an existing song, never a real artist's or band's name, voice or likeness (describe genres, "
          "eras and sounds instead). Reply with JSON only, no markdown.")

LYRIC_RULES = ("Lyrics format (ACE Music): sections each start with a tag in square brackets, like [Verse 1], [Pre-Chorus], "
               "[Chorus], [Bridge], [Outro], optionally with a short arrangement note after a dash, e.g. "
               "[Chorus - Full Band, Stacked Harmonies]. One sung phrase per line, similar line lengths within a section, "
               "background vocals in parentheses. Repeat the chorus words in full each time it returns. A tag with no lines "
               "is an instrumental passage, e.g. [Guitar Solo - Warm Tone].")

STYLE_PROMPT = ("The person's idea for a song: {idea}\n{extra}\nPropose {n} clearly different style briefs for it (different "
                "genre or era, mood, groove and instrumentation each; never two versions of one idea). Reply as JSON: "
                "{{\"options\": [{{\"name\": \"a two to four word name\", \"genre\": \"main genre\", \"subgenre\": \"a precise "
                "style or fusion\", \"mood\": \"one or two words\", \"groove\": \"the beat or feel\", \"energy\": \"calm | medium "
                "| high | builds from calm to explosive\", \"vocal\": \"the voice, or instrumental (no vocals)\", \"language\": "
                "\"the language sung\", \"bpm\": a number, \"keyscale\": \"like A minor or E♭ major\", \"timesignature\": 3 or 4 "
                "or 6, \"duration\": seconds (60 to 240), \"production\": \"the sound of the mix in a few words\", "
                "\"instruments\": [\"four to six instruments\"], \"why\": \"one sentence on why it fits\"}}]}}")

LYRICS_PROMPT = ("Write original lyrics for this song.\nIdea: {idea}\nStyle: {style}\nLanguage: {language}\nStructure: {structure}\n"
                 "Length: about {seconds} seconds of music.\n{note}\n" + LYRIC_RULES +
                 "\nReply as JSON: {{\"title\": \"a short song title\", \"lyrics\": \"the full lyrics with section tags and line breaks\"}}")

REVISE_PROMPT = ("Here are the song's lyrics:\n{lyrics}\n\nStyle: {style}\nThe person asks: {ask}\nRevise the lyrics to do what "
                 "they ask and nothing else (keep the rest). " + LYRIC_RULES +
                 "\nReply as JSON: {{\"lyrics\": \"the full revised lyrics\", \"changed\": \"one sentence on what you changed\"}}")

REVIEW_PROMPT = ("The person wrote these lyrics for a song:\n{lyrics}\n\nStyle: {style}\nReview them for singability with ACE "
                 "Music: section tags, structure (is there a chorus, is it repeated in full), line lengths and syllable fit for "
                 "the tempo ({bpm} BPM), and anything that would be rushed. Do not rewrite their words unasked. " + LYRIC_RULES +
                 "\nReply as JSON: {{\"ok\": true or false, \"notes\": [\"up to five short suggestions\"], \"fixed\": \"the "
                 "lyrics with only your suggested fixes applied (tags added, a chorus repeated in full, very long lines "
                 "split), or an empty string when nothing needs fixing\"}}")

ENSEMBLE_PROMPT = ("Style brief: {style}\nThe instrument groups to choose from, with their instruments:\n{groups}\nSuggest an "
                   "ensemble for this song. Reply as JSON: {{\"groups\": [group names], \"picked\": [instruments from the lists], "
                   "\"exclude\": [at most two group names that must clearly be absent, usually none], \"why\": \"one sentence\"}}")

VARIANTS_PROMPT = ("A song in progress.\nIdea: {idea}\nCurrent take: style {style}; instruments {instruments}; tempo {bpm} BPM; key "
                   "{key}; {lyrics_state}.\n{note}\nPropose {n} different directions for the next round of takes, each ONE deliberate "
                   "creative change the person can hear, chosen from: style (same song in another genre), instruments (another "
                   "ensemble), tempo, key (a key change), lyrics_chorus (a new chorus), ending (keep the start, write a new "
                   "ending), seed (same brief, a fresh performance). Never two of the same kind.\nReply as JSON: "
                   "{{\"options\": [{{\"kind\": \"style | instruments | tempo | key | lyrics_chorus | ending | seed\", \"label\": "
                   "\"what changes, under eight words\", \"why\": \"one sentence\", \"genre\": \"for style\", \"subgenre\": \"for style\", "
                   "\"mood\": \"for style\", \"instruments\": [\"for instruments\"], \"bpm\": a number for tempo, \"keyscale\": \"for key\", "
                   "\"chorus\": \"the new chorus lines for lyrics_chorus\"}}]}}")

FALLBACK_STYLES = [
    {"name": "Bright indie pop", "genre": "indie pop", "subgenre": "dream pop", "mood": "hopeful", "groove": "straight", "energy": "medium",
     "vocal": "soft female vocal", "bpm": 112, "keyscale": "D major", "timesignature": 4, "duration": 120,
     "production": "shimmering guitars, wide reverb", "instruments": ["clean electric guitar", "warm synth pads", "electric bass", "acoustic drum kit"]},
    {"name": "Late-night lo-fi", "genre": "lo-fi hip hop", "subgenre": "jazz-hop", "mood": "laid-back", "groove": "laid-back behind the beat",
     "energy": "calm", "vocal": "instrumental (no vocals)", "bpm": 82, "keyscale": "F minor", "timesignature": 4, "duration": 120,
     "production": "dusty, warm, vinyl crackle", "instruments": ["Rhodes electric piano", "breakbeat drums", "upright bass", "vinyl crackle"]},
    {"name": "Cinematic swell", "genre": "orchestral score", "subgenre": "epic trailer", "mood": "triumphant", "groove": "half-time",
     "energy": "builds from calm to explosive", "vocal": "choir", "bpm": 90, "keyscale": "C minor", "timesignature": 4, "duration": 120,
     "production": "huge hall, wide stereo", "instruments": ["string section", "French horn", "timpani", "orchestral choir"]},
    {"name": "Porch folk", "genre": "acoustic folk", "subgenre": "americana", "mood": "nostalgic", "groove": "shuffle", "energy": "medium",
     "vocal": "warm male vocal", "bpm": 100, "keyscale": "G major", "timesignature": 4, "duration": 120,
     "production": "close, organic, room sound", "instruments": ["acoustic guitar", "banjo", "upright bass", "hand percussion"]},
    {"name": "Neon synthwave", "genre": "synthwave", "subgenre": "retrowave", "mood": "euphoric", "groove": "four-on-the-floor", "energy": "high",
     "vocal": "breathy female vocal", "bpm": 118, "keyscale": "A minor", "timesignature": 4, "duration": 120,
     "production": "glossy 80s reverb, gated snare", "instruments": ["analog synth lead", "arpeggiated synth", "synth bass", "808 drums"]},
]

COPYRIGHT = re.compile(r"\b(lyrics|words)\s+(?:of|to|from|for)\s+['\"“]?[A-Z]|\bby\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?\b.*\b(lyrics|song|voice)\b|"
                       r"\bsound(?:s)?\s+(?:exactly\s+)?like\s+[A-Z][a-z]+|\bin the voice of\b|\bsing(?:s|ing)? like\s+[A-Z]", re.I)


def asks_for_existing(text: str) -> bool:
    """A request that reads like an existing song's lyrics or a named artist's voice (declined, an original offered)."""
    return bool(COPYRIGHT.search(text or ""))


def style_line(style: dict) -> str:
    s = style or {}
    bits = [s.get("subgenre") or s.get("genre"), s.get("mood"), s.get("groove") and f"{s['groove']} groove", s.get("vocal"),
            s.get("bpm") and f"{s['bpm']} BPM", s.get("keyscale")]
    return ", ".join(str(b) for b in bits if b) or "not chosen yet"


def clean_style(o: dict) -> dict | None:
    if not isinstance(o, dict):
        return None
    out = {}
    for k in ("name", "genre", "subgenre", "mood", "groove", "energy", "vocal", "language", "keyscale", "production", "why"):
        v = o.get(k)
        if isinstance(v, str) and v.strip():
            out[k] = re.sub(r"\s+", " ", v).strip()[:120]
    for k, lo, hi in (("bpm", 40, 220), ("duration", 30, 600), ("timesignature", 2, 12)):
        try:
            if o.get(k) is not None:
                out[k] = max(lo, min(hi, int(float(o[k]))))
        except (TypeError, ValueError):
            pass
    if out.get("timesignature") not in (None, 3, 4, 6):
        out["timesignature"] = 4
    inst = o.get("instruments")
    if isinstance(inst, list):
        out["instruments"] = [str(i)[:40] for i in inst if i][:8]
    if not (out.get("genre") or out.get("subgenre")):
        return None
    out.setdefault("name", out.get("subgenre") or out["genre"])
    return out


def ensemble_from_list(names: list[str]) -> dict:
    picked, groups = [], []
    for name in names or []:
        low = name.lower()
        for g, items in catalog.INSTRUMENTS.items():
            hit = next((i for i in items if i.lower() == low or i.lower() in low or low in i.lower()), None)
            if hit:
                picked.append(hit)
                if g not in groups:
                    groups.append(g)
                break
        else:
            picked.append(name)
    return {"groups": groups, "picked": picked, "exclude": []}


def lyrics_ok(text: str) -> bool:
    return bool(text) and "[" in text and len(text.strip()) > 40


class Writer:
    def __init__(self, brain) -> None:
        self.brain = brain

    async def styles(self, idea: str, n: int = 3, extra: str = "", seed: int = 0) -> list[dict]:
        data = await self.brain.ask_json(SYSTEM, STYLE_PROMPT.format(idea=idea, n=n, extra=extra), 1400, 0.9) if self.brain else None
        got = [s for s in (clean_style(o) for o in ((data or {}).get("options") or [])) if s] if isinstance(data, dict) else []
        if len(got) < n:
            pool = FALLBACK_STYLES[:]
            random.Random(seed or len(idea)).shuffle(pool)
            got += [dict(p, why="a contrasting take on your idea") for p in pool if p["name"] not in {g["name"] for g in got}][: n - len(got)]
        for g in got:
            g["source"] = "brain" if data else "built-in"
        return got[:n]

    async def lyrics(self, idea: str, style: dict, language: str = "English", structure: str = "verse-chorus",
                     seconds: int = 120, note: str = "") -> dict:
        parts = catalog.STRUCTURES.get(structure) or catalog.STRUCTURES["verse-chorus"]
        data = await self.brain.ask_json(SYSTEM, LYRICS_PROMPT.format(idea=idea, style=style_line(style), language=language,
                                                                      structure=", ".join(parts), seconds=seconds,
                                                                      note=f"The person adds: {note}" if note else ""), 1400, 0.9) if self.brain else None
        if isinstance(data, dict) and lyrics_ok(str(data.get("lyrics") or "")):
            return {"title": str(data.get("title") or "")[:80], "lyrics": str(data["lyrics"]).strip(), "source": "brain"}
        return {"title": idea[:40].title(), "lyrics": self.fallback_lyrics(idea, parts), "source": "built-in"}

    @staticmethod
    def fallback_lyrics(idea: str, parts: list[str]) -> str:
        theme = re.sub(r"[^\w\s']", "", idea).strip().split()
        word = (theme[-1] if theme else "light").lower()
        verse = [f"I keep a little {word} in my pocket", "Walking where the city lights begin",
                 "Every step a whisper, every corner", "Something in the night is letting in"]
        chorus = [f"Oh, {word}, carry me on", "Over the rooftops, into the dawn", f"Oh, {word}, don't let it go",
                  "Hold on to the glow"]
        out = []
        for p in parts:
            if p.startswith("Verse"):
                out.append(f"[{p}]\n" + "\n".join(verse))
            elif "Chorus" in p or p == "Drop":
                out.append(f"[{p} - Full Band]\n" + "\n".join(chorus))
            elif p == "Bridge":
                out.append("[Bridge - Stripped Back]\nWhen the night gets quiet\nI can hear it call")
            else:
                out.append(f"[{p}]")
        return "\n\n".join(out)

    async def revise(self, lyrics: str, style: dict, ask: str) -> dict | None:
        if not self.brain:
            return None
        data = await self.brain.ask_json(SYSTEM, REVISE_PROMPT.format(lyrics=lyrics, style=style_line(style), ask=ask), 1500, 0.8)
        if isinstance(data, dict) and lyrics_ok(str(data.get("lyrics") or "")):
            return {"lyrics": str(data["lyrics"]).strip(), "changed": str(data.get("changed") or "")[:240]}
        return None

    async def review(self, lyrics: str, style: dict) -> dict:
        data = await self.brain.ask_json(SYSTEM, REVIEW_PROMPT.format(lyrics=lyrics, style=style_line(style),
                                                                      bpm=(style or {}).get("bpm") or "about 110"), 1500, 0.4) if self.brain else None
        if isinstance(data, dict) and isinstance(data.get("notes"), list):
            fixed = str(data.get("fixed") or "").strip()
            return {"ok": bool(data.get("ok")), "notes": [str(n)[:200] for n in data["notes"]][:5],
                    "fixed": fixed if lyrics_ok(fixed) and fixed != lyrics.strip() else "", "source": "brain"}
        return self.plain_review(lyrics)

    @staticmethod
    def plain_review(lyrics: str) -> dict:
        notes, fixed = [], lyrics
        if "[" not in lyrics:
            notes.append("There are no section tags; I can add [Verse 1] and [Chorus] so ACE Music knows the structure.")
            stanzas = [s for s in re.split(r"\n\s*\n", lyrics.strip()) if s.strip()]
            fixed = "\n\n".join(f"[{'Chorus' if i % 2 else 'Verse ' + str(i // 2 + 1)}]\n{s.strip()}" for i, s in enumerate(stanzas))
        if not re.search(r"\[\s*chorus", lyrics, re.I):
            notes.append("There is no [Chorus]; a repeated chorus gives the song a hook.")
        long = [ln for ln in lyrics.splitlines() if len(ln.split()) > 12 and not ln.startswith("[")]
        if long:
            notes.append(f"{len(long)} line(s) have more than 12 words; long lines get rushed. Split them in two.")
        return {"ok": not notes, "notes": notes, "fixed": fixed if fixed != lyrics else "", "source": "built-in"}

    async def ensemble(self, style: dict) -> dict:
        groups = "\n".join(f"- {g}: {', '.join(items)}" for g, items in catalog.INSTRUMENTS.items())
        data = await self.brain.ask_json(SYSTEM, ENSEMBLE_PROMPT.format(style=style_line(style), groups=groups), 600, 0.6) if self.brain else None
        if isinstance(data, dict) and isinstance(data.get("picked"), list) and data["picked"]:
            known = {g for g in catalog.INSTRUMENTS}
            return {"groups": [g for g in data.get("groups") or [] if g in known],
                    "picked": [str(p)[:40] for p in data["picked"]][:10],
                    "exclude": [g for g in data.get("exclude") or [] if g in known][:2], "why": str(data.get("why") or "")[:200],
                    "source": "brain"}
        if (style or {}).get("instruments"):
            return {**ensemble_from_list(style["instruments"]), "why": "the instruments of the style brief", "source": "built-in"}
        return {**catalog.ENSEMBLES["rock band"], "exclude": [], "why": "a safe default band", "source": "built-in"}

    async def variants(self, idea: str, spec: dict, n: int = 3, note: str = "", seed: int = 0) -> list[dict]:
        style = spec.get("style") or {}
        inst = catalog.instrument_text(spec.get("instruments")) or "not set"
        lyrics_state = "instrumental" if spec.get("instrumental") else "with lyrics"
        data = await self.brain.ask_json(SYSTEM, VARIANTS_PROMPT.format(
            idea=idea, style=style_line(style), instruments=inst, bpm=spec.get("bpm") or style.get("bpm") or "free",
            key=spec.get("keyscale") or style.get("keyscale") or "free", lyrics_state=lyrics_state,
            note=f"The person asks: {note}" if note else "", n=n), 1200, 0.9) if self.brain else None
        out, kinds = [], set()
        for o in ((data or {}).get("options") or []) if isinstance(data, dict) else []:
            if not isinstance(o, dict):
                continue
            kind = str(o.get("kind") or "").strip()
            if kind not in ("style", "instruments", "tempo", "key", "lyrics_chorus", "ending", "seed") or kind in kinds:
                continue
            if kind == "lyrics_chorus" and (spec.get("instrumental") or not str(o.get("chorus") or "").strip()):
                continue
            kinds.add(kind)
            out.append({**o, "kind": kind, "label": str(o.get("label") or kind)[:80], "why": str(o.get("why") or "")[:200]})
        fallback = [{"kind": "seed", "label": "Same brief, a fresh performance"},
                    {"kind": "tempo", "label": "Push the tempo up", "bpm": int((spec.get("bpm") or style.get("bpm") or 110) * 1.12)},
                    {"kind": "instruments", "label": "Strip it back to strings", "instruments": ["string quartet", "solo cello", "harp"]},
                    {"kind": "ending", "label": "Keep the start, new ending"},
                    {"kind": "key", "label": "Lift it into a new key", "keyscale": "E major" if "minor" not in str(spec.get("keyscale") or style.get("keyscale") or "") else "C minor"},
                    {"kind": "style", "label": "Same song as late-night lo-fi", "genre": "lo-fi hip hop", "subgenre": "jazz-hop", "mood": "laid-back"}]
        random.Random(seed).shuffle(fallback[1:])
        for f in fallback:
            if len(out) >= n:
                break
            if f["kind"] not in kinds:
                kinds.add(f["kind"])
                out.append({**f, "why": "a built-in direction"})
        return out[:n]
