"""Make the tutorial video's background music: one original instrumental ACE take, through the app's normal queue."""
import json
import time
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:8790"
OUT = Path(__file__).resolve().parents[2] / "data" / "tutorial" / "music-bed.mp3"


def call(path, body=None):
    req = urllib.request.Request(BASE + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="GET" if body is None else "POST")
    with urllib.request.urlopen(req, timeout=900) as r:
        return json.loads(r.read())


view = call("/api/projects", {"idea": "a calm, warm instrumental theme for a how-to video about making music",
                              "title": "Tutorial theme"})
pid = view["id"]
call(f"/api/projects/{pid}/act", {"action": "style:set", "payload": {"style": {
    "genre": "Lo-fi", "subgenre": "Chillhop", "mood": "Warm, gentle, curious", "groove": "Laid-back swing",
    "vocal": "instrumental (no vocals)", "bpm": 84, "duration": 150}}})
call(f"/api/projects/{pid}/act", {"action": "instruments:set", "payload": {"instruments": {
    "picked": ["Electric piano", "Upright bass", "Brushed drums", "Vibraphone", "Soft pads"]}}})
call(f"/api/projects/{pid}/act", {"action": "lyrics:instrumental"})
call(f"/api/projects/{pid}/act", {"action": "make:first", "payload": {"n": 1, "abc": False}})
t0 = time.time()
while time.time() - t0 < 1800:
    v = call(f"/api/projects/{pid}")
    takes = [n for n in v["nodes"].values() if n.get("parent")]
    if takes and takes[0]["status"] in ("done", "failed", "stopped"):
        break
    time.sleep(10)
take = takes[0]
print(pid, take["id"], take["status"], take.get("spec", {}).get("duration"))
if take["status"] == "done":
    with urllib.request.urlopen(f"{BASE}/api/projects/{pid}/nodes/{take['id']}/export.mp3?master=streaming", timeout=600) as r:
        OUT.write_bytes(r.read())
    print("wrote", OUT, OUT.stat().st_size)
