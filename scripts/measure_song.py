"""Measure one ACE Music song end to end: time to first audio, total time vs song length, peak memory in use.

    python scripts/measure_song.py --duration 60 --out data/measure/first.mp3
"""
import argparse, json, os, sys, time, urllib.request, threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from gms import machine  # noqa: E402  (Linux /proc/meminfo or macOS vm_stat)

ACE = os.environ.get("ACE_URL", "http://127.0.0.1:23765")
CAPTION = ("Warm indie pop, bright clean electric guitar, soft synth pads, punchy drums, round electric bass. "
           "Gentle female vocal, hopeful and light. Builds into a sing-along chorus.")
LYRICS = """[Verse 1 - Clean Guitar, Soft Drums, Female Vocal]
Paper boats along the gutter
Racing down to find the sea
Every streetlight starts to flutter
Like it knows the way for me

[Chorus - Full Band, Bright Synths, Stacked Vocals]
Follow the lights, follow the lights
All of the windows are glowing tonight
Follow the lights, I'll be alright
Carry me home on a river of light

[Outro - Guitar Fades]
Carry me home"""


def call(path, body=None):
    data = None if body is None else json.dumps(body).encode()
    with urllib.request.urlopen(urllib.request.Request(ACE + path, data=data), timeout=60) as r:
        return json.load(r)


def mem_used_gib():
    return machine.total_gib() - machine.available_gib()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--duration", type=float, default=60)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--no-abc", action="store_true")
    ap.add_argument("--out", default="data/measure/song.mp3")
    a = ap.parse_args()
    base = mem_used_gib()
    peak = [base]
    stop = threading.Event()
    def sample():
        while not stop.is_set():
            peak[0] = max(peak[0], mem_used_gib()); time.sleep(0.2)
    threading.Thread(target=sample, daemon=True).start()
    t0 = time.monotonic()
    song = call("/api/sessions", {"caption": CAPTION, "lyrics": LYRICS, "duration": a.duration, "seed": a.seed, "abc": not a.no_abc})
    sid, seen, first, plan, end = song["id"], 0, None, None, 0
    while True:
        page = call(f"/api/sessions/{sid}/events?since={seen}")
        for e in page["events"]:
            seen = e["seq"]
            if e["event"] == "audio":
                end = e["end"]
                if first is None:
                    first = time.monotonic() - t0
            if e["event"] == "metadata":
                plan = e["metadata"]
        if page["status"] in ("complete", "stopped", "failed"):
            break
        time.sleep(0.25)
    total = time.monotonic() - t0
    stop.set()
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(f"{ACE}/api/sessions/{sid}/mp3", timeout=120) as r:
        Path(a.out).write_bytes(r.read())
    seconds = end / 48000
    print(json.dumps({"id": sid, "status": page["status"], "requested_s": a.duration, "audio_s": round(seconds, 1),
                      "first_audio_s": round(first or -1, 2), "total_s": round(total, 2),
                      "realtime_factor": round(seconds / total, 2) if total else None,
                      "mem_used_before_gib": round(base, 1), "mem_used_peak_gib": round(peak[0], 1),
                      "plan": plan, "file": a.out}, indent=1))

main()
