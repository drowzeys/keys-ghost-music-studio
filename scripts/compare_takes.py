"""A rough, measured check that an instrument change is audible: per take, the share of energy under 150 Hz (bass and
kick), the high-band transient strength (spectral flux above 4 kHz, which drums dominate) and the spectral centroid.
It does not name instruments; it shows whether e.g. "string quartet, no drums" moved the sound the way it should.

    python scripts/compare_takes.py a.mp3 b.mp3 ...
"""

import subprocess
import sys

import numpy as np


def features(path: str) -> dict:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-ar", "22050", "-f", "f32le", "-"],
                         capture_output=True).stdout
    x = np.frombuffer(raw, np.float32)
    n, hop, sr = 2048, 512, 22050
    frames = 1 + (len(x) - n) // hop
    idx = np.arange(n)[None, :] + hop * np.arange(frames)[:, None]
    mag = np.abs(np.fft.rfft(x[idx] * np.hanning(n), axis=1))
    f = np.fft.rfftfreq(n, 1 / sr)
    power = mag ** 2
    low = power[:, f < 150].sum() / power.sum()
    hi = np.log1p(mag[:, f > 4000])
    flux = np.maximum(0, np.diff(hi, axis=0)).sum(axis=1)
    centroid = float((power * f).sum(axis=1).sum() / power.sum())
    return {"seconds": round(len(x) / sr, 1), "low_150hz_share": round(float(low), 3),
            "hi_transient_flux": round(float(flux.mean()), 2), "centroid_hz": round(centroid)}


if __name__ == "__main__":
    for p in sys.argv[1:]:
        print(p.rsplit("/", 3)[-2] if "/" in p else p, features(p))
