"""Loudness and finishing, with FFmpeg (ideas from SoundBot's audition panel, GPL-3.0, reimplemented here; no code
copied): EBU R128 loudness of a take (integrated LUFS, true peak, loudness range), a few mastering presets for exports,
and waveform peaks for the page's region view (an idea from both SoundBot and Remiqora)."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import numpy as np

PRESETS = {
    "natural": {"label": "As made", "filter": None,
                "what": "ACE Music's own mix, loudness-matched by ACE to about -16 LUFS"},
    "streaming": {"label": "Streaming (-14 LUFS)", "filter": "", "target": (-14, -1.5),
                  "what": "the level most streaming services play at, peaks kept under -1 dBTP"},
    "loud": {"label": "Loud (-9 LUFS)", "filter": "acompressor=threshold=-18dB:ratio=3:attack=10:release=120:makeup=2",
             "target": (-9, -1.5), "after": "alimiter=limit=0.82:level=false",
             "what": "a gentle compressor, then up to a loud master with a limiter"},
    "warm": {"label": "Warm", "filter": "equalizer=f=220:t=q:w=1:g=2.5,highshelf=f=7000:g=-2.5", "target": (-14, -1.5),
             "what": "a little more low-mid body, softer highs, streaming level"},
    "bright": {"label": "Bright", "filter": "highshelf=f=6500:g=3,equalizer=f=300:t=q:w=1:g=-1.5", "target": (-14, -1.5),
               "what": "more air and presence, streaming level"},
}


def loudness(path: Path) -> dict:
    """EBU R128: integrated loudness (LUFS), true peak (dBTP) and loudness range (LU)."""
    done = subprocess.run(["ffmpeg", "-nostats", "-v", "info", "-i", str(path), "-af", "ebur128=peak=true", "-f", "null", "-"],
                          capture_output=True, text=True, timeout=300)
    text = done.stderr[done.stderr.rfind("Summary:"):]

    def grab(label: str):
        m = re.search(label + r"\s*:?\s*(-?[\d.]+|-inf)", text)
        return None if not m or m.group(1) == "-inf" else float(m.group(1))
    return {"lufs": grab(r"I:"), "true_peak_dbtp": grab(r"Peak:"), "lra_lu": grab(r"LRA:")}


def master(src: Path, out: Path, preset: str) -> Path:
    """The take through a preset, as 48 kHz WAV (cached by the caller); "natural" returns the source. Loudness targets
    use FFmpeg's loudnorm in two passes (measure, then a linear gain to the target), true peak kept 1.5 dB down so the
    MP3/AAC encode stays under 0 dBTP."""
    p = PRESETS.get(preset) or PRESETS["natural"]
    if not p.get("filter") and not p.get("target"):
        return src
    tone = p.get("filter") or "anull"
    chain = tone
    if p.get("target"):
        i, tp = p["target"]
        probe = subprocess.run(["ffmpeg", "-nostats", "-v", "info", "-i", str(src), "-af", f"{tone},loudnorm=I={i}:TP={tp}:LRA=11:print_format=json",
                                "-f", "null", "-"], capture_output=True, text=True, timeout=600).stderr
        m = json.loads(probe[probe.rfind("{"): probe.rfind("}") + 1])
        chain = (f"{tone},loudnorm=I={i}:TP={tp}:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
                 f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    if p.get("after"):
        chain += "," + p["after"]
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-af", chain + ",aresample=48000", "-ar", "48000", str(out)],
                   capture_output=True, timeout=600, check=True)
    return out


def peaks(path: Path, bins: int = 800) -> dict:
    """Min/max pairs for a waveform view, and the length."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", "8000", "-f", "f32le", "-"],
                         capture_output=True, timeout=300).stdout
    x = np.frombuffer(raw, np.float32)
    if not len(x):
        return {"seconds": 0, "peaks": []}
    n = max(1, len(x) // bins)
    x = x[: n * (len(x) // n)].reshape(-1, n)
    return {"seconds": round(len(raw) / 4 / 8000, 2),
            "peaks": [[round(float(a), 3), round(float(b), 3)] for a, b in zip(x.min(1), x.max(1))]}
