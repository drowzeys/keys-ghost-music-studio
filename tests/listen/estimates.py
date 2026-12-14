"""How good are the app's own tempo/key estimates on the test set (what "Match its tempo, key and length" uses, and
what the listening brief keeps)? Uploads each test file (no project) and scores bpm_estimate/key_estimate."""
import json, sys, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from bench import TEST, DATA, bpm_score, key_score
truth = json.loads((TEST / "truth.json").read_text())
rows = {}
for name, t in truth.items():
    req = urllib.request.Request("http://127.0.0.1:8790/api/uploads", data=(TEST / f"{name}.mp3").read_bytes(),
                                 headers={"Content-Type": "application/octet-stream", "x-filename": f"{name}.mp3"}, method="POST")
    info = json.loads(urllib.request.urlopen(req, timeout=600).read())
    plan = t.get("plan") or {}
    b, k = info.get("bpm_estimate"), info.get("key_estimate") or ""
    rows[name] = {"bpm_estimate": b, "key_estimate": k, "truth_bpm": plan.get("bpm"), "truth_key": plan.get("keyscale"),
                  "tempo": bpm_score(f"{b} BPM", int(plan.get("bpm") or 0)) if b else 0.0, "key": key_score(k, str(plan.get("keyscale")))}
    print(name, rows[name])
avg = {m: round(sum(r[m] for r in rows.values()) / len(rows), 2) for m in ("tempo", "key")}
print("mean", avg)
(DATA / "estimates.json").write_text(json.dumps({"rows": rows, "mean": avg}, indent=1))
