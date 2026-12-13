"""What the style and instrument pickers offer, and how each choice reaches ACE Music.

ACE Music V1 Flash reads two texts (a description and lyrics with section tags) and a few values it writes straight
into its plan: duration, bpm, keyscale ("F# minor"), timesignature (beats per bar), an ABC score to follow, and the
seed. Everything else here (genre, mood, groove, energy, vocal, instruments) can only be said in the description and
in the lyrics' section notes, so the page marks those as hints and the tempo, key, metre and length as hard controls
(``HARD``). See docs/PROMPTING.md in the ACE Music repository.
"""

from __future__ import annotations

HARD = ("duration", "bpm", "keyscale", "timesignature")  # written into ACE's plan as values; everything else is a hint

GENRES = {
    "Pop": ["synth pop", "dream pop", "indie pop", "city pop", "electropop", "bedroom pop", "power ballad", "K-pop style dance pop"],
    "Rock": ["indie rock", "alt rock", "garage rock", "post-rock", "shoegaze", "classic rock", "surf rock", "stoner rock"],
    "Electronic": ["house", "deep house", "techno", "trance", "drum and bass", "dubstep", "synthwave", "downtempo", "UK garage", "chiptune", "IDM"],
    "Hip Hop & R&B": ["boom bap", "trap", "lo-fi hip hop", "neo-soul", "contemporary R&B", "G-funk", "jazz rap"],
    "Jazz & Blues": ["swing", "bebop", "cool jazz", "jazz fusion", "bossa nova", "delta blues", "electric blues", "big band"],
    "Folk & Country": ["acoustic folk", "indie folk", "bluegrass", "honky tonk", "americana", "Celtic folk", "sea shanty"],
    "Soul & Funk": ["funk", "disco", "Motown-era soul", "gospel", "afrobeat"],
    "Classical & Cinematic": ["orchestral score", "string quartet", "solo piano", "baroque", "minimalist", "epic trailer", "chamber music"],
    "Ambient & New Age": ["ambient", "drone", "new age", "meditation", "space music"],
    "Metal & Punk": ["heavy metal", "metalcore", "doom metal", "pop punk", "hardcore punk", "post-punk"],
    "World": ["reggae", "ska", "dancehall", "cumbia", "salsa", "flamenco", "highlife", "bhangra", "J-pop", "Latin pop", "fado"],
    "Fusions": ["jazz-hop", "folktronica", "orchestral dubstep", "synth-funk", "Latin jazz", "trip hop", "afro-house",
                "country trap", "baroque pop", "psychedelic soul", "ambient chiptune", "flamenco fusion"],
}

MOODS = ["warm", "melancholic", "euphoric", "dreamy", "dark", "playful", "tense", "hopeful", "nostalgic", "triumphant",
         "intimate", "mysterious", "laid-back", "aggressive", "romantic", "eerie"]

GROOVES = ["straight", "swing", "shuffle", "half-time", "double-time", "four-on-the-floor", "breakbeat", "syncopated",
           "waltz feel", "laid-back behind the beat", "driving"]

ENERGY = ["very calm", "calm", "medium", "high", "explosive", "builds from calm to explosive"]

VOCALS = ["instrumental (no vocals)", "female vocal", "male vocal", "duet (female and male)", "choir", "soft breathy vocal",
          "powerful belted vocal", "raspy vocal", "falsetto", "rap verses", "spoken word"]

LANGUAGES = ["English", "Spanish", "French", "German", "Italian", "Portuguese", "Japanese", "Korean", "Chinese", "Russian",
             "Hindi", "Arabic", "Turkish", "Dutch", "Swedish", "Polish", "Indonesian", "Vietnamese", "Thai"]

KEYS = [f"{n} {m}" for m in ("major", "minor") for n in ("C", "C#", "D", "E♭", "E", "F", "F#", "G", "A♭", "A", "B♭", "B")]

TIME_SIGNATURES = {3: "3/4", 4: "4/4", 6: "6/8"}

STRUCTURES = {
    "verse-chorus": ["Intro", "Verse 1", "Chorus", "Verse 2", "Chorus", "Bridge", "Final Chorus", "Outro"],
    "short (one minute)": ["Intro", "Verse 1", "Chorus", "Outro"],
    "AABA": ["Intro", "Verse 1", "Verse 2", "Bridge", "Verse 3", "Outro"],
    "build and drop": ["Intro", "Build", "Drop", "Breakdown", "Build", "Drop", "Outro"],
    "through-composed": ["Opening", "Development", "Climax", "Resolution"],
}

INSTRUMENTS = {
    "drums & percussion": ["acoustic drum kit", "brushed drums", "808 drums", "breakbeat drums", "hand percussion", "congas", "taiko", "shaker", "tambourine"],
    "bass": ["electric bass", "upright bass", "synth bass", "808 bass", "slap bass"],
    "keys & piano": ["grand piano", "upright piano", "Rhodes electric piano", "Wurlitzer", "Hammond organ", "harpsichord", "clavinet"],
    "synths & pads": ["analog synth lead", "warm synth pads", "arpeggiated synth", "supersaw chords", "FM bells", "modular textures"],
    "guitars": ["acoustic guitar", "fingerpicked nylon guitar", "clean electric guitar", "distorted electric guitar", "slide guitar", "pedal steel", "banjo", "mandolin"],
    "strings": ["string quartet", "string section", "solo violin", "solo cello", "pizzicato strings", "harp"],
    "brass": ["trumpet", "trombone", "French horn", "brass section", "tuba"],
    "woodwinds": ["flute", "clarinet", "alto saxophone", "tenor saxophone", "oboe", "bassoon"],
    "orchestral": ["full orchestra", "timpani", "glockenspiel", "celesta", "orchestral choir"],
    "world & ethnic": ["sitar", "tabla", "oud", "koto", "erhu", "kalimba", "steel drums", "bagpipes", "accordion", "djembe"],
    "electronic FX": ["risers and sweeps", "vinyl crackle", "glitch effects", "tape delay throws", "sidechain pumping", "field recordings"],
    "choir & vocal textures": ["gospel choir", "vocal chops", "humming", "background oohs and aahs", "chant"],
}

ENSEMBLES = {
    "rock band": {"groups": ["drums & percussion", "bass", "guitars"], "picked": ["acoustic drum kit", "electric bass", "distorted electric guitar", "clean electric guitar"]},
    "string quartet": {"groups": ["strings"], "picked": ["string quartet", "solo violin", "solo cello"], "exclude": ["drums & percussion"]},
    "jazz trio": {"groups": ["keys & piano", "bass", "drums & percussion"], "picked": ["grand piano", "upright bass", "brushed drums"]},
    "orchestra": {"groups": ["strings", "brass", "woodwinds", "orchestral"], "picked": ["full orchestra", "string section", "French horn", "flute", "timpani"]},
    "lo-fi kit": {"groups": ["drums & percussion", "keys & piano", "electronic FX", "bass"], "picked": ["breakbeat drums", "Rhodes electric piano", "vinyl crackle", "upright bass"]},
    "EDM stack": {"groups": ["drums & percussion", "synths & pads", "bass", "electronic FX"], "picked": ["808 drums", "supersaw chords", "synth bass", "risers and sweeps", "sidechain pumping"]},
    "acoustic folk": {"groups": ["guitars", "strings", "drums & percussion"], "picked": ["acoustic guitar", "mandolin", "solo violin", "hand percussion"]},
    "synthwave rig": {"groups": ["synths & pads", "drums & percussion", "bass"], "picked": ["analog synth lead", "warm synth pads", "arpeggiated synth", "synth bass", "808 drums"]},
    "funk band": {"groups": ["drums & percussion", "bass", "guitars", "brass", "keys & piano"], "picked": ["acoustic drum kit", "slap bass", "clean electric guitar", "brass section", "clavinet"]},
    "solo piano": {"groups": ["keys & piano"], "picked": ["grand piano"], "exclude": ["drums & percussion"]},
}


def catalog() -> dict:
    """Everything the page's pickers show, with which controls are hard and which are hints."""
    return {"genres": GENRES, "moods": MOODS, "grooves": GROOVES, "energy": ENERGY, "vocals": VOCALS, "languages": LANGUAGES,
            "keys": KEYS, "time_signatures": TIME_SIGNATURES, "structures": STRUCTURES, "instruments": INSTRUMENTS,
            "ensembles": ENSEMBLES, "hard": list(HARD),
            "notes": {"hard": "written into ACE Music's plan as a value (tempo, key, metre, length)",
                      "hint": "said in the song's description and section notes; ACE Music usually follows it, but it is not a guarantee"}}


def instrument_text(inst: dict | None) -> str:
    """The instrument picks as description words, with the excluded groups said plainly ("no drums")."""
    inst = inst or {}
    picked = [p for p in inst.get("picked") or [] if p]
    groups = [g for g in inst.get("groups") or [] if g]
    exclude = [g for g in inst.get("exclude") or [] if g]
    covered = {g for g, items in INSTRUMENTS.items() if any(p in items for p in picked)}
    words = list(picked) + [g for g in groups if g not in covered]
    out = ""
    if words:
        out = "Instrumentation: " + ", ".join(words)
    if exclude:
        plain = [{"drums & percussion": "drums or percussion", "choir & vocal textures": "choir"}.get(g, g) for g in exclude]
        out += ("; " if out else "") + "no " + ", no ".join(plain)
    if inst.get("only") and words:
        out += "; only these instruments, nothing else"
    return out


def compose_caption(style: dict | None, instruments: dict | None, free: str = "") -> str:
    """The ACE description from the style brief and the instrument picks: genre, vocal, instruments, mood, groove,
    energy, production; the tempo and key are said in words too (the values themselves go into the plan)."""
    s = style or {}
    parts = []
    genre = ", ".join(x for x in [s.get("genre"), s.get("subgenre")] if x)
    if genre:
        parts.append(genre[0].upper() + genre[1:])
    vocal = s.get("vocal") or ""
    if vocal:
        lang = s.get("language")
        sung = lang and lang.lower() not in ("none", "n/a", "instrumental") and "instrumental" not in vocal
        parts.append(vocal + (f", sung in {lang}" if sung else ""))
    it = instrument_text(instruments)
    if it:
        parts.append(it)
    mood = s.get("mood")
    if mood:
        parts.append(f"{mood} mood")
    if s.get("groove"):
        parts.append(f"{s['groove']} groove")
    if s.get("energy"):
        parts.append(f"energy: {s['energy']}")
    if s.get("bpm"):
        parts.append(f"{int(s['bpm'])} BPM")
    if s.get("production"):
        parts.append(s["production"])
    if free:
        parts.append(free.strip())
    text = ". ".join(p.strip().rstrip(".") for p in parts if p and p.strip())
    return (text + ".") if text else ""


def plan_values(style: dict | None) -> dict:
    """The hard controls ACE writes into its plan: only the ones set."""
    s = style or {}
    out = {}
    if s.get("duration"):
        out["duration"] = max(10.0, min(600.0, float(s["duration"])))
    if s.get("bpm"):
        out["bpm"] = max(30, min(250, int(s["bpm"])))
    if s.get("keyscale"):
        out["keyscale"] = str(s["keyscale"])
    if s.get("timesignature"):
        out["timesignature"] = int(s["timesignature"])
    return out
