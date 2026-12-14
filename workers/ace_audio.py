"""Real audio into ACE Music V1 Flash's own spaces, with HoppouAI's community models (ACE Music v1 Flash Community
License: research, learning and personal use; not commercial):

- tokens: the Flash Audio Tokenizer (fine-tuned from ManyOtherFunctions' WannabeTokenizer V3) turns audio into the 25 Hz
  music tokens Flash reads and writes (IDs 0..32767). Used for the Reference slot of Flash's prompt (a sound reference)
  and as the music already written when a recording is continued.
- latent: the Flash Latent Encoder (YuE2 VAE encoder, CC BY-NC 4.0, then HoppouAI's 43M translator) turns audio into the
  [frames, 128] latent Flash's DiT renders against, so a continuation carries the recording's own sound.

The models' own code is imported at run time from their downloaded folders (wannabe_tokenizer, flash_encode.py), not
copied here. Runs in ACE Music's Python environment (torch, torchaudio, transformers). One process per request.

    python workers/ace_audio.py tokens|latent|both <audio> --out <dir> [--part loudest|start|whole] [--seconds 40]
Writes tokens.npy / latent.npy and result.json (timings, peak GPU memory).
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=("tokens", "latent", "both"))
    ap.add_argument("audio")
    ap.add_argument("--out", required=True)
    ap.add_argument("--part", choices=("loudest", "start", "whole"), default="whole")
    ap.add_argument("--seconds", type=int, default=40)
    ap.add_argument("--gain-db", type=float, default=0.0)
    a = ap.parse_args()
    models = Path(os.environ.get("GMS_ACE_AUDIO_MODELS", str(Path.home() / "models" / "gms-models")))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    import numpy as np
    import torch

    device = os.environ.get("GMS_DEVICE") or ("cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu")
    result = {"device": device}
    t0 = time.monotonic()
    if a.what in ("tokens", "both"):
        sys.path.insert(0, str(models / "Yue2-WannabeTokenizer"))
        from wannabe_tokenizer import WannabeTokenizer
        from wannabe_tokenizer.audio import SAMPLE_RATE, load_audio

        wave = load_audio(a.audio)
        whole = wave.shape[1] // SAMPLE_RATE
        start = 0
        if a.part != "whole" and whole > a.seconds:
            if a.part == "loudest":  # the loudest stretch, as HoppouAI's reference script picks it
                power = wave[:, : whole * SAMPLE_RATE].pow(2).mean(0).reshape(whole, SAMPLE_RATE).mean(1).numpy()
                start = int(np.convolve(power, np.ones(a.seconds), "valid").argmax())
            wave = wave[:, start * SAMPLE_RATE: (start + a.seconds) * SAMPLE_RATE]
        tok = WannabeTokenizer(str(models / "flash-audio-tokenizer" / "flash-audiotok-v1.safetensors"), device=device)
        ids = np.asarray(tok.tokenize(wave), dtype=np.int32)
        np.save(out / "tokens.npy", ids)
        result.update(tokens=int(len(ids)), tokens_from_s=start, tokens_s=round(time.monotonic() - t0, 1))
        del tok
        if device == "cuda":
            torch.cuda.empty_cache()
    if a.what in ("latent", "both"):
        t1 = time.monotonic()
        sys.path.insert(0, str(models / "flash-latent-encoder"))
        import flash_encode  # HoppouAI's script: its loader, the YuE2 VAE pass and the translator

        audio = flash_encode.load_audio(a.audio, a.gain_db)
        yue = flash_encode.yue2_latent(audio, str(models / "yue2-vae"), device)
        latent = flash_encode.translate(yue, str(models / "flash-latent-encoder" / "flash-latent-translator-v1.safetensors"), device)
        np.save(out / "latent.npy", np.ascontiguousarray(latent.numpy(), dtype=np.float32))  # row order, as Flash reads it
        result.update(latent_frames=int(latent.shape[0]), latent_s=round(time.monotonic() - t1, 1))
    if device == "cuda":
        result["peak_gpu_gib"] = round(torch.cuda.max_memory_allocated() / 2**30, 2)
    result["total_s"] = round(time.monotonic() - t0, 1)
    (out / "result.json").write_text(json.dumps(result))
    print(json.dumps(result))


if __name__ == "__main__":
    main()
