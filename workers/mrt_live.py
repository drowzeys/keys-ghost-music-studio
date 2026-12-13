"""Live mode engine: Magenta RealTime 2 (mrt2_small; Google DeepMind, weights CC-BY-4.0, code Apache-2.0) generating
music continuously in 200 ms chunks, steered live by a style (text, or the sound of a take), MIDI notes (a pianoroll
with onsets: the notes the person holds) and a drums switch. Measured on the DGX Spark through JAX: 14 ms per 40 ms
frame warm (RTF 0.36), worst 200 ms chunk 82 ms, so it keeps ahead of real time with headroom.

The app runs this as a child process: control lines (JSON) on stdin, audio on stdout as frames of
[4-byte little-endian length][int16 stereo 48 kHz PCM]. It keeps about ``AHEAD_S`` of audio generated ahead of the
wall clock, so a change of notes or style is heard within roughly that much time plus the network.

    {"type": "style", "text": "warm flute"} | {"type": "style_audio", "path": "x.wav", "weight": 0.5}
    {"type": "notes", "on": [60, 64], "off": [62]} | {"type": "all_off"} | {"type": "drums", "on": true}
    {"type": "params", "temperature": 1.1, "top_k": 40, "cfg_musiccoca": 3.0, "cfg_notes": 1.0} | {"type": "quit"}
"""

import json
import os
import struct
import sys
import threading
import time

os.environ.setdefault("XLA_PYTHON_CLIENT_PREALLOCATE", "true")  # a fixed JAX pool (see mrt_worker.py)
os.environ.setdefault("XLA_PYTHON_CLIENT_MEM_FRACTION", "0.16")
AHEAD_S = float(os.environ.get("MRT_AHEAD_S", 0.35))
CHUNK = 5  # frames of 40 ms: 200 ms


def main() -> None:
    import numpy as np
    from magenta_rt import audio, paths
    paths.set_magenta_home(os.environ["MRT_HOME"])
    from magenta_rt import MagentaRTJax
    from magenta_rt.config import DRUM_PIANOROLL, MUSICCOCA, PIANOROLL_WITH_ONSETS

    size = os.environ.get("MRT_SIZE", "mrt2_small")
    mrt = MagentaRTJax(size=size, temperature=1.1, top_k=40, cfg_scales={"musiccoca": 3.0, "notes": 1.0, "drums": 1.0})
    lock = threading.Lock()
    st = {"emb": np.asarray(mrt.embed_style("warm electric piano and soft drums", use_mapper=True), dtype=np.float32),
          "held": set(), "onsets": set(), "drums": True, "params": {"temperature": 1.1, "top_k": 40, "cfg_musiccoca": 3.0, "cfg_notes": 1.0},
          "quit": False, "notes_used": False}

    def control():
        for line in sys.stdin:
            try:
                m = json.loads(line)
            except ValueError:
                continue
            t = m.get("type")
            with lock:
                if t == "style" and m.get("text"):
                    st["emb"] = np.asarray(mrt.embed_style(m["text"][:200], use_mapper=True), dtype=np.float32)
                elif t == "style_audio" and m.get("path"):
                    import soundfile as sf
                    x, sr = sf.read(m["path"], dtype="float32", always_2d=True)
                    e = np.asarray(mrt.embed_style(audio.Waveform(x[: sr * 30], sr)), dtype=np.float32)
                    w = float(m.get("weight", 0.5))
                    st["emb"] = (1 - w) * st["emb"] + w * e
                elif t == "notes":
                    for n in m.get("on") or []:
                        if 0 <= int(n) < 128:
                            st["held"].add(int(n)); st["onsets"].add(int(n))
                    for n in m.get("off") or []:
                        st["held"].discard(int(n))
                    st["notes_used"] = True
                elif t == "all_off":
                    st["held"].clear()
                elif t == "drums":
                    st["drums"] = bool(m.get("on"))
                elif t == "params":
                    st["params"].update({k: float(v) for k, v in m.items() if k in st["params"]})
                elif t == "quit":
                    st["quit"] = True
                    return
        st["quit"] = True

    threading.Thread(target=control, daemon=True).start()
    out = sys.stdout.buffer
    # warm up (compile for the chunk shape) before saying ready
    state = None
    for _ in range(2):
        _, state = mrt.generate(conditioning={MUSICCOCA.key: st["emb"]}, frames=CHUNK, state=state)
    sys.stderr.write(json.dumps({"ready": True, "size": size}) + "\n"); sys.stderr.flush()
    started, made = time.monotonic(), 0.0
    while not st["quit"]:
        ahead = made - (time.monotonic() - started)
        if ahead > AHEAD_S:
            time.sleep(min(0.02, ahead - AHEAD_S))
            continue
        with lock:
            cond = {MUSICCOCA.key: st["emb"]}
            if st["notes_used"]:
                roll = [0] * 128
                for n in st["held"]:
                    roll[n] = 2 if n in st["onsets"] else 1
                st["onsets"].clear()
                cond[PIANOROLL_WITH_ONSETS.key] = roll
            else:
                cond[PIANOROLL_WITH_ONSETS.key] = [-1] * 128  # no notes given: the model plays freely
            cond[DRUM_PIANOROLL.key] = [1 if st["drums"] else 0]
            p = dict(st["params"])
        wav, state = mrt.generate(conditioning=cond, frames=CHUNK, state=state, temperature=p["temperature"], top_k=int(p["top_k"]),
                                  cfg_scales={"musiccoca": p["cfg_musiccoca"], "notes": p["cfg_notes"], "drums": 1.0})
        pcm = (np.clip(wav.samples, -1, 1) * 32767).astype("<i2").tobytes()
        out.write(struct.pack("<I", len(pcm)) + pcm)
        out.flush()
        made += CHUNK * 0.04
        if ahead < -0.5:  # fell behind (a stall): restart the clock instead of bursting
            started, made = time.monotonic(), 0.0


if __name__ == "__main__":
    main()
