"""Magenta RealTime (Google DeepMind; weights CC-BY-4.0, code Apache-2.0) offline "jam": generates N seconds of music
steered by a text style and/or an audio example (MusicCoCa embedding, mixed), through the library's JAX path, and
writes a 48 kHz stereo WAV. On this GPU mrt2_small runs at about real time and mrt3_base at 1.7x real time (measured,
workers/mrt_bench.py), so this is an offline render, not live accompaniment.

    MRT_HOME=<dir with resources/ and checkpoints/> python workers/mrt_worker.py --size mrt2_small --seconds 30 \
        --prompt "warm flute" [--audio example.wav --audio-weight 0.5] --out jam.wav --result result.json
"""

import argparse
import json
import os
import time

# a fixed JAX pool: measured 22.9 GiB peak (vs 29.8 with JAX's default growth) at full speed
os.environ.setdefault("XLA_PYTHON_CLIENT_PREALLOCATE", "true")
os.environ.setdefault("XLA_PYTHON_CLIENT_MEM_FRACTION", "0.16")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--size", default="mrt2_small")
    ap.add_argument("--seconds", type=float, default=30)
    ap.add_argument("--prompt", default="")
    ap.add_argument("--audio", default=None)
    ap.add_argument("--audio-weight", type=float, default=0.5)
    ap.add_argument("--temperature", type=float, default=1.1)
    ap.add_argument("--top-k", type=int, default=40)
    ap.add_argument("--drums", default="free", choices=["free", "on", "off"])
    ap.add_argument("--out", required=True)
    ap.add_argument("--result", required=True)
    a = ap.parse_args()
    import numpy as np
    from magenta_rt import audio, paths
    paths.set_magenta_home(os.environ["MRT_HOME"])
    from magenta_rt import MagentaRTJax
    from magenta_rt.config import DRUM_PIANOROLL, MUSICCOCA

    t0 = time.monotonic()
    cfg = {"musiccoca": 3.0, "notes": 0.1, "drums": 1.0}
    mrt = MagentaRTJax(size=a.size, temperature=a.temperature, top_k=a.top_k, cfg_scales=cfg)
    load_s = time.monotonic() - t0
    parts, weights = [], []
    if a.prompt:
        parts.append(np.asarray(mrt.embed_style(a.prompt, use_mapper=True), dtype=np.float32)); weights.append(1.0 - (a.audio_weight if a.audio else 0))
    if a.audio:
        import soundfile as sf
        x, sr = sf.read(a.audio, dtype="float32", always_2d=True)
        x = x[: sr * 30]  # MusicCoCa reads a short excerpt
        parts.append(np.asarray(mrt.embed_style(audio.Waveform(x, sr)), dtype=np.float32)); weights.append(a.audio_weight)
    if not parts:
        parts, weights = [np.asarray(mrt.embed_style("ambient", use_mapper=True), dtype=np.float32)], [1.0]
    emb = sum(w * p for w, p in zip(weights, parts)) / max(1e-6, sum(weights))
    t1 = time.monotonic()
    chunks, state = [], None
    for _ in range(int(np.ceil(a.seconds))):  # one second at a time, carrying the stream's state
        cond = {MUSICCOCA.key: emb}
        if a.drums != "free":
            cond[DRUM_PIANOROLL.key] = [1 if a.drums == "on" else 0]
        wav, state = mrt.generate(conditioning=cond, frames=25, state=state)
        chunks.append(wav.samples)
    gen_s = time.monotonic() - t1
    out = audio.Waveform(np.concatenate(chunks, axis=0)[: int(a.seconds * wav.sample_rate)], wav.sample_rate)
    out.write(a.out)
    with open(a.result, "w") as f:
        json.dump({"ok": True, "size": a.size, "seconds": a.seconds, "load_s": round(load_s, 1), "generate_s": round(gen_s, 1),
                   "rtf": round(gen_s / a.seconds, 2)}, f)


if __name__ == "__main__":
    main()
