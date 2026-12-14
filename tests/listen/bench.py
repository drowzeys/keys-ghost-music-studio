"""Bake-off for the listening model: each candidate captions the original test set (tests/listen/make_testset.py),
one model at a time in its own process, and is scored against what ACE Music was asked to make.

    bench.py run <model>      caption the test set with one model -> data/listen/bench-<model>.json
    bench.py score            score every bench-*.json -> table on stdout, data/listen/scores.json

Scores (per take, averaged): genre named, instruments recalled (share of the asked ones named), vocals right (instrumental
vs sung, and male/female/rap when sung), tempo within 8 % (or half/double), key right (same key; relative key half).
"""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "listen"
TEST = DATA / "testset"
PY = ROOT / ".venv-listen" / "bin" / "python"

GENRE = {"rock": ["rock"], "piano": ["classical", "piano", "neoclassical", "solo piano"], "edm": ["house", "edm", "electronic", "dance", "trance"],
         "jazz": ["jazz", "swing", "bebop", "big band"], "strings": ["classical", "string quartet", "chamber", "orchestral", "cinematic"],
         "hiphop": ["hip-hop", "hip hop", "rap", "boom bap", "boom-bap"], "country": ["country", "americana", "folk"],
         "bossa": ["bossa", "latin", "brazilian", "samba"]}
SYN = {"electric guitar": ["electric guitar", "distorted guitar", "guitar riff", "power chord"], "bass guitar": ["bass guitar", "electric bass", "bass"],
       "drum kit": ["drum", "drums", "kit"], "grand piano": ["piano"], "synthesizer pads": ["synth pad", "pads", "synth"],
       "synth bass": ["synth bass", "bassline", "bass"], "drum machine": ["drum machine", "programmed drums", "electronic drums", "808", "beat", "kick"],
       "upright bass": ["upright bass", "double bass", "walking bass", "bass"], "brushed drums": ["brush", "drums"],
       "tenor saxophone": ["sax"], "violin": ["violin"], "viola": ["viola"], "cello": ["cello"],
       "turntables": ["scratch", "turntable", "vinyl"], "acoustic guitar": ["acoustic guitar", "strummed guitar"],
       "pedal steel": ["pedal steel", "steel guitar", "slide guitar"], "fiddle": ["fiddle", "violin"],
       "nylon-string guitar": ["nylon", "classical guitar", "acoustic guitar", "guitar"], "flute": ["flute"],
       "light percussion": ["percussion", "shaker", "rimshot", "brush"]}
KEYS = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
ALIAS = {"Db": "C#", "D#": "Eb", "Gb": "F#", "G#": "Ab", "A#": "Bb", "Cb": "B", "Fb": "E", "E#": "F", "B#": "C"}


def norm_key(k: str):
    m = re.search(r"\b([A-G])\s*(#|b|♯|♭|-?sharp|-?flat)?\s*(major|minor|maj|min|m\b)", k, re.I)
    if not m:
        return None
    acc = (m.group(2) or "").lower().replace("♯", "#").replace("♭", "b")
    acc = "#" if "sharp" in acc or acc == "#" else ("b" if "flat" in acc or acc == "b" else "")
    root = ALIAS.get(m.group(1).upper() + acc, m.group(1).upper() + acc)
    mode = "minor" if m.group(3).lower().startswith("min") or m.group(3) == "m" else "major"
    return (KEYS.index(root) if root in KEYS else None), mode


def key_score(text: str, truth: str) -> float:
    t, said = norm_key(truth), norm_key(text)
    if not t or not said or said[0] is None:
        return 0.0
    if said == t:
        return 1.0
    rel = ((t[0] + 3) % 12, "major") if t[1] == "minor" else ((t[0] - 3) % 12, "minor")
    return 0.5 if said == rel else 0.0


def bpm_score(text: str, truth: int) -> float:
    for m in re.finditer(r"(\d{2,3}(?:\.\d)?)\s*(?:-\s*\d{2,3}\s*)?(?:bpm|beats per minute)", text, re.I):
        v = float(m.group(1))
        if any(abs(v * f - truth) <= 0.08 * truth for f in (1, 2, 0.5)):
            return 1.0
        return 0.0
    return 0.0


def vocal_score(text: str, truth: dict) -> float:
    t = text.lower()
    instr_said = bool(re.search(r"\binstrumental\b|no vocals|without vocals|absence of vocals|no singing", t))
    if truth["instrumental"]:
        return 1.0 if instr_said or not re.search(r"vocal|singer|sings|sung|rap", t) else 0.0
    if instr_said and not re.search(r"vocal|singer|sings|sung|rap", t):
        return 0.0
    want = truth["asked"]["vocal"]
    if "rap" in want:
        return 1.0 if re.search(r"\brap|mc\b|spoken", t) else 0.5
    sex = "female" if "female" in want else "male"
    other = "male" if sex == "female" else "female"
    if re.search(rf"\b{sex}\b", t) and not re.search(rf"\b{other}\b", t):
        return 1.0
    return 0.5 if re.search(r"vocal|singer|sings|sung", t) else 0.0


def score_one(name: str, text: str, truth: dict) -> dict:
    t = text.lower()
    genre = 1.0 if any(g in t for g in GENRE[name]) else 0.0
    inst = truth["instruments"]
    hit = sum(1 for i in inst if any(s in t for s in SYN.get(i.lower(), [i.lower()])))
    plan = truth.get("plan") or {}
    return {"genre": genre, "instruments": hit / len(inst), "vocals": vocal_score(text, truth),
            "tempo": bpm_score(text, int(plan.get("bpm") or truth["asked"]["bpm"])),
            "key": key_score(text, str(plan.get("keyscale") or truth["asked"]["keyscale"]))}


def release_brain():
    """Let the Studio's brain go first (~31 GB): a 16-17 GB captioner beside it and ACE tripped the 20 GiB guard once."""
    import urllib.request
    try:
        urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:7870/api/memory/release", data=b'{"modules": ["bolt"]}',
                                                      headers={"Content-Type": "application/json"}, method="POST"), timeout=60).read()
    except Exception:  # noqa: BLE001
        pass


def run(model: str):
    release_brain()
    truth = json.loads((TEST / "truth.json").read_text())
    files = [str(TEST / f"{n}.mp3") for n in truth] + [str(ROOT / "tests" / "fixtures" / "original-melody.mp3")]
    out = DATA / f"bench-{model}.json"
    # weights from $GMS_LISTEN_MODELS (local.env), one folder per candidate (see workers/listen_worker.py MODELS)
    subprocess.run([str(PY), str(ROOT / "workers" / "listen_worker.py"), model, str(out), *files], check=True,
                   env={**os.environ, "HF_HUB_OFFLINE": "1"})


def score():
    truth = json.loads((TEST / "truth.json").read_text())
    table = {}
    for f in sorted(DATA.glob("bench-*.json")):
        rep = json.loads(f.read_text())
        rows = {}
        for r in rep["results"]:
            name = Path(r["file"]).stem
            if name in truth:
                rows[name] = score_one(name, r["text"], truth[name])
        keys = ["genre", "instruments", "vocals", "tempo", "key"]
        avg = {k: round(sum(x[k] for x in rows.values()) / max(1, len(rows)), 2) for k in keys}
        avg["overall"] = round(sum(avg[k] for k in keys) / len(keys), 3)
        secs = [r["seconds"] for r in rep["results"] if not r.get("error")]
        table[rep["model"]] = {**avg, "load_s": rep["load_s"], "s_per_song": round(sum(secs) / max(1, len(secs)), 1),
                               "gpu_peak_gib": rep["gpu_peak_gib"], "memavailable_drop_gib": rep["memavailable_drop_gib"],
                               "errors": sum(1 for r in rep["results"] if r.get("error")), "per_song": rows}
    (DATA / "scores.json").write_text(json.dumps(table, indent=1))
    cols = ["overall", "genre", "instruments", "vocals", "tempo", "key", "s_per_song", "load_s", "gpu_peak_gib", "memavailable_drop_gib", "errors"]
    print("model".ljust(20) + "".join(c[:12].rjust(13) for c in cols))
    for m, v in table.items():
        print(m.ljust(20) + "".join(str(v[c]).rjust(13) for c in cols))


if __name__ == "__main__":
    {"run": lambda: run(sys.argv[2]), "score": score}[sys.argv[1]]()
