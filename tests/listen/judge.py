"""Judge the with/without takes against the source recording's truth (genre named, share of its instruments named):
  plan   ACE Music's own plan caption for each take (what ACE set out to make)
  heard  an independent listener's caption of each finished take (Music Flamingo, a different model from the captioner)
    judge.py plan | heard-run | heard"""
import json, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from bench import GENRE, SYN, DATA, TEST, PY, ROOT, release_brain
from withwithout import ARMS, SONGS

truth = json.loads((TEST / "truth.json").read_text())
res = json.loads((DATA / "withwithout.json").read_text())


def score(name, text):
    t = text.lower()
    inst = truth[name]["instruments"]
    return {"genre": 1.0 if any(g in t for g in GENRE[name]) else 0.0,
            "instruments": sum(1 for i in inst if any(s in t for s in SYN.get(i.lower(), [i.lower()]))) / len(inst)}


def table(texts, title):
    print(f"== {title}")
    print("song".ljust(10) + "".join(a.rjust(20) for a in ARMS))
    tot = {a: [0, 0, 0] for a in ARMS}
    for song in SONGS:
        row = []
        for a in ARMS:
            s = score(song, texts.get(f"{song}/{a}", ""))
            tot[a][0] += s["genre"]; tot[a][1] += s["instruments"]; tot[a][2] += 1
            row.append(f"g{s['genre']:.0f} i{s['instruments']:.2f}")
        print(song.ljust(10) + "".join(c.rjust(20) for c in row))
    print("mean".ljust(10) + "".join(f"g{v[0] / v[2]:.2f} i{v[1] / v[2]:.2f}".rjust(20) for v in tot.values()))
    return {a: {"genre": v[0] / v[2], "instruments": v[1] / v[2]} for a, v in tot.items()}


if sys.argv[1] == "plan":
    out = table({k: (r.get("plan") or {}).get("caption", "") for k, r in res.items()}, "ACE's plan for each take")
    (DATA / "judge-plan.json").write_text(json.dumps(out, indent=1))
elif sys.argv[1] == "heard-run":
    release_brain()
    files = [r["file"] for r in res.values() if r.get("file")]
    subprocess.run([str(PY), str(ROOT / "workers" / "listen_worker.py"), "music-flamingo", str(DATA / "judge-heard-raw.json"), *files], check=True)
else:
    raw = json.loads((DATA / "judge-heard-raw.json").read_text())
    by_file = {r["file"]: r["text"] for r in raw["results"]}
    out = table({k: by_file.get(r.get("file"), "") for k, r in res.items()}, "Music Flamingo hearing each finished take")
    (DATA / "judge-heard.json").write_text(json.dumps(out, indent=1))
