"""What this machine is, for the app's memory checks and for what it can run.

Two kinds of machine are known:

- Linux with an NVIDIA GPU (the DGX Spark this app was built on): memory is read from ``/proc/meminfo``; a new CUDA
  process can only get ``MemFree`` (on GB10 the GPU's free memory excludes the page cache), the guards watch
  ``MemAvailable``.
- macOS on Apple silicon: unified memory read from ``vm_stat`` (free + inactive + speculative + purgeable pages, the
  same estimate ACE Music shows) and ``hw.memsize``. Metal can use the file cache's pages, so "free for a model" and
  "available" are the same number there.

``GMS_PROFILE`` (``mac`` | ``linux``) overrides the detection. ``GMS_DISABLE`` (comma-separated: ``ming``, ``listen``,
``magenta``, ``music_video``, ``audio_in``) turns tabs off on purpose, with that reason shown in the app. On a Mac,
an engine whose measured or estimated memory does not fit in this Mac's memory is turned off with a plain message
instead of being started and killed (``NEEDS_GIB``; ``GMS_NEEDS_<FEATURE>_GIB`` overrides one).
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from functools import lru_cache

MAC = (os.environ.get("GMS_PROFILE") or ("mac" if sys.platform == "darwin" else "linux")) == "mac"
PROFILE = "mac" if MAC else "linux"

# the machine memory each heavy engine needs to be offered on a Mac, in GB (with ACE Music's ~25 GB beside it).
# Ming: 50.5 GiB peak measured on CUDA (bf16), assumed the same on MPS; the captioner: 17.2 GiB measured on CUDA;
# Magenta: mrt2_small through MLX (measured on an M5 Ultra, see README); H3 through the Imagination Studio's own engine.
NEEDS_GIB = {"ming": 96, "listen": 48, "magenta": 24, "music_video": 128, "audio_in": 32}
NAMES = {"ming": "Ming-Image (covers and pictures)", "listen": "the listening model (ACE-Step Captioner)",
         "magenta": "Magenta RealTime (Live and jams)", "music_video": "music videos (MiniMax H3)",
         "audio_in": "reading recordings into ACE Music (HoppouAI tokenizer and encoder)"}


def _meminfo() -> dict:
    out = {}
    with open("/proc/meminfo") as f:
        for line in f:
            k, v = line.split(":", 1)
            out[k] = int(v.split()[0]) / 1048576
    return out


def _vm_stat() -> dict:
    text = subprocess.run(["vm_stat"], capture_output=True, text=True, timeout=5).stdout
    size = int((re.search(r"page size of (\d+) bytes", text) or [0, 16384])[1])
    pages = {m[1].strip().lower(): int(m[2]) for m in re.finditer(r"^([^:\n]+):\s+(\d+)\.?$", text, re.M)}
    return {k: v * size / 2**30 for k, v in pages.items()}


@lru_cache(maxsize=1)
def total_gib() -> float:
    if MAC:
        try:
            return int(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, timeout=5).stdout) / 2**30
        except (ValueError, OSError):
            return 0.0
    return _meminfo().get("MemTotal", 0.0)


def available_gib() -> float:
    """What the machine can still give without swapping (the number the memory guard watches)."""
    if MAC:
        try:
            p = _vm_stat()
        except OSError:
            return 0.0
        return sum(p.get(k, 0.0) for k in ("pages free", "pages inactive", "pages speculative", "pages purgeable"))
    return _meminfo().get("MemAvailable", 0.0)


def gpu_free_gib() -> float:
    """What a new GPU process can get: MemFree on Linux (GB10 cannot use the page cache), all of it on a Mac."""
    if MAC:
        return available_gib()
    return _meminfo().get("MemFree", 0.0)


def guard_floor_gib() -> float:
    """The memory guard's floor: GMS_GUARD_GIB, else 20 GB on machines with 96 GB or more (a DGX Spark shows ~120) and an eighth of the memory on small ones."""
    if os.environ.get("GMS_GUARD_GIB"):
        return float(os.environ["GMS_GUARD_GIB"])
    return 20.0 if total_gib() >= 96 else max(2.0, round(total_gib() / 8, 1))


def disabled(feature: str) -> str | None:
    """Why ``feature`` is off on this machine, or None when it may run."""
    off = {x.strip() for x in os.environ.get("GMS_DISABLE", "").split(",") if x.strip()}
    if feature in off:
        return f"{NAMES.get(feature, feature)} is turned off on this machine (GMS_DISABLE)"
    if MAC:
        need = float(os.environ.get(f"GMS_NEEDS_{feature.upper()}_GIB", NEEDS_GIB.get(feature, 0)))
        have = total_gib()
        if have and need > have:
            return (f"{NAMES.get(feature, feature)} needs a Mac with about {need:.0f} GB of memory; this one has "
                    f"{have:.0f} GB, so it is off here")
    return None


def summary() -> dict:
    return {"profile": PROFILE, "total_gib": round(total_gib(), 1), "available_gib": round(available_gib(), 1),
            "guard_floor_gib": guard_floor_gib(), "off": {f: disabled(f) for f in NEEDS_GIB if disabled(f)}}
