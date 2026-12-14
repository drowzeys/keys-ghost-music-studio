"""Same seed, with and without the listening model: does a heard caption bring new takes closer to the upload?

For each instrumental test recording (original ACE takes from make_testset.py, uploaded like a user's file), four
projects with the same seed and the same "match its tempo, key and length" start:
    values            only the measured tempo, key and length (what the Ghost could do before: "I can't hear it")
    values+listen     plus the listening model's brief (style, instruments, ACE caption, section notes)
    values+ref        plus the existing sound reference (HoppouAI tokens in ACE's Reference slot)
    values+ref+listen both
Writes data/listen/withwithout.json; tests/listen/judge.py scores the takes (ACE's plans, and an independent listener).
(CLAP was tried as the judge first: under transformers 5.20 its embeddings came out near-orthogonal for everything, so
its numbers were not used.)

    withwithout.py make      make the takes through the running app (one at a time, ACE's normal queue)
"""
import json
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "listen"
TEST = DATA / "testset"
BASE = "http://127.0.0.1:8790"
SONGS = ["piano", "jazz", "strings", "bossa"]
ARMS = ["values", "values+listen", "values+ref", "values+ref+listen"]
SEED = 424242


def call(path, body=None, headers=None, data=None, timeout=1800):
    hd = {"Content-Type": "application/json", **(headers or {})}
    payload = data if data is not None else (None if body is None else json.dumps(body).encode())
    req = urllib.request.Request(BASE + path, data=payload, headers=hd, method="GET" if payload is None else "POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def act(pid, action, **payload):
    return call(f"/api/projects/{pid}/act", {"action": action, "payload": payload})


def make():
    out = DATA / "withwithout.json"
    res = json.loads(out.read_text()) if out.exists() else {}
    for song in SONGS:
        for arm in ARMS:
            key = f"{song}/{arm}"
            if key in res and res[key].get("status") == "done":
                continue
            v = call("/api/projects", {"idea": "a new piece like my recording", "title": f"With/without: {song} {arm}"})
            pid = v["id"]
            call(f"/api/projects/{pid}/brief", {"seed": SEED})
            up = call("/api/uploads", data=(TEST / f"{song}.mp3").read_bytes(),
                      headers={"Content-Type": "application/octet-stream", "x-filename": f"{song}.mp3", "x-project": pid})
            uid = up["id"]
            act(pid, "lyrics:instrumental")
            act(pid, "upload:use", upload=uid, how="values")
            t0 = time.time()
            if "ref" in arm:
                act(pid, "upload:use", upload=uid, how="reference")
            if "listen" in arm:
                act(pid, "upload:use", upload=uid, how="listen")
            prep = time.time() - t0
            b = call(f"/api/projects/{pid}")["brief"]
            call(f"/api/projects/{pid}/brief", {"instrumental": True})
            act(pid, "make:first", n=1, abc=False)
            take = None
            while time.time() - t0 < 1800:
                nodes = call(f"/api/projects/{pid}")["nodes"]
                takes = [n for n in nodes.values() if n.get("parent")]
                if takes and takes[0]["status"] in ("done", "failed", "stopped"):
                    take = takes[0]
                    break
                time.sleep(8)
            row = {"pid": pid, "upload": uid, "status": take and take["status"], "prep_s": round(prep, 1),
                   "caption_sent": None, "free": b.get("free"), "style": b.get("style"), "lyrics": b.get("lyrics"), "seed": take and take["spec"].get("seed")}
            if take and take["status"] == "done":
                dst = DATA / "ww" / f"{song}-{arm.replace('+', '_')}.mp3"
                dst.parent.mkdir(parents=True, exist_ok=True)
                with urllib.request.urlopen(f"{BASE}/api/projects/{pid}/nodes/{take['id']}/take.mp3", timeout=300) as r:
                    dst.write_bytes(r.read())
                row.update(file=str(dst), plan=take.get("plan"))
            res[key] = row
            out.write_text(json.dumps(res, indent=1))
            print(key, row["status"], row["seed"], (row.get("plan") or {}).get("caption", "")[:120], flush=True)


if __name__ == "__main__":
    {"make": make}[sys.argv[1]]()
