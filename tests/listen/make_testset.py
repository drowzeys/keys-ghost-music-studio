"""Original test music for choosing the listening model: short ACE takes in deliberately different styles, made
through the app's normal queue. The asked style (and ACE's own plan) is the ground truth a captioner should recover.
Writes data/listen/testset/<name>.mp3 and truth.json."""
import json
import time
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:8790"
OUT = Path(__file__).resolve().parents[2] / "data" / "listen" / "testset"

SET = [
    ("rock", {"genre": "Rock", "subgenre": "Hard rock", "mood": "Energetic, defiant", "vocal": "male vocal", "bpm": 140, "keyscale": "E minor"},
     ["Electric guitar", "Bass guitar", "Drum kit"], "a road trip that starts at midnight", False),
    ("piano", {"genre": "Classical", "subgenre": "Solo piano", "mood": "Tender, reflective", "vocal": "instrumental (no vocals)", "bpm": 70, "keyscale": "Ab major"},
     ["Grand piano"], "snow falling on an empty station", True),
    ("edm", {"genre": "Electronic", "subgenre": "Progressive house", "mood": "Euphoric", "vocal": "female vocal", "bpm": 128, "keyscale": "F minor"},
     ["Synthesizer pads", "Synth bass", "Drum machine"], "lights over a summer festival", False),
    ("jazz", {"genre": "Jazz", "subgenre": "Swing", "mood": "Playful", "vocal": "instrumental (no vocals)", "bpm": 160, "keyscale": "Bb major"},
     ["Upright bass", "Grand piano", "Brushed drums", "Tenor saxophone"], "a cat walking along the rooftops", True),
    ("strings", {"genre": "Classical", "subgenre": "String quartet", "mood": "Dramatic, tense", "vocal": "instrumental (no vocals)", "bpm": 96, "keyscale": "D minor"},
     ["Violin", "Viola", "Cello"], "a storm rolling over the harbour", True),
    ("hiphop", {"genre": "Hip-hop", "subgenre": "Boom bap", "mood": "Confident", "vocal": "male rap", "bpm": 90, "keyscale": "C minor"},
     ["Drum machine", "Synth bass", "Turntables"], "building a treehouse with friends", False),
    ("country", {"genre": "Country", "subgenre": "Country pop", "mood": "Warm, nostalgic", "vocal": "female vocal", "bpm": 104, "keyscale": "G major"},
     ["Acoustic guitar", "Pedal steel", "Fiddle", "Drum kit"], "a porch swing on a late summer evening", False),
    ("bossa", {"genre": "Latin", "subgenre": "Bossa nova", "mood": "Breezy, relaxed", "vocal": "instrumental (no vocals)", "bpm": 120, "keyscale": "D major"},
     ["Nylon-string guitar", "Flute", "Light percussion"], "a slow afternoon by the sea", True),
]


def call(path, body=None):
    req = urllib.request.Request(BASE + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="GET" if body is None else "POST")
    with urllib.request.urlopen(req, timeout=900) as r:
        return json.loads(r.read())


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    truth_file = OUT / "truth.json"
    truth = json.loads(truth_file.read_text()) if truth_file.exists() else {}
    for name, style, inst, idea, instrumental in SET:
        if name in truth and (OUT / f"{name}.mp3").exists():
            continue
        v = call("/api/projects", {"idea": idea, "title": f"Listening test: {name}"})
        pid = v["id"]
        call(f"/api/projects/{pid}/act", {"action": "style:set", "payload": {"style": {**style, "duration": 45}}})
        call(f"/api/projects/{pid}/act", {"action": "instruments:set", "payload": {"instruments": {"picked": inst}}})
        if instrumental:
            call(f"/api/projects/{pid}/act", {"action": "lyrics:instrumental"})
        else:
            call(f"/api/projects/{pid}/act", {"action": "lyrics:agent"})
            call(f"/api/projects/{pid}/act", {"action": "lyrics:approve"})
        call(f"/api/projects/{pid}/act", {"action": "make:first", "payload": {"n": 1, "abc": False}})
        t0 = time.time()
        take = None
        while time.time() - t0 < 1200:
            nodes = call(f"/api/projects/{pid}")["nodes"]
            takes = [n for n in nodes.values() if n.get("parent")]
            if takes and takes[0]["status"] in ("done", "failed", "stopped"):
                take = takes[0]
                break
            time.sleep(8)
        if not take or take["status"] != "done":
            print(name, "failed", take and take.get("error"))
            continue
        with urllib.request.urlopen(f"{BASE}/api/projects/{pid}/nodes/{take['id']}/take.mp3", timeout=300) as r:
            (OUT / f"{name}.mp3").write_bytes(r.read())
        spec = take.get("spec") or {}
        truth[name] = {"pid": pid, "node": take["id"], "asked": style, "instruments": inst, "instrumental": instrumental,
                       "plan": take.get("plan"), "lyrics": (spec.get("lyrics") or "")[:2000]}
        truth_file.write_text(json.dumps(truth, indent=1))
        print(name, "done", (take.get("plan") or {}).get("bpm"), (take.get("plan") or {}).get("keyscale"))


if __name__ == "__main__":
    main()
