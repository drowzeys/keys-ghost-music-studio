"""Cover art with Ming-Image-0.2-Design (inclusionAI, MIT): loads the model once, renders every job, writes results.

    MING_SRC=<Ming-Image checkout> python workers/ming_worker.py --model <weights dir> --jobs jobs.json --result result.json

jobs.json: [{"prompt", "width", "height", "seed", "out"}]. Uses the checkout's own ``load_model_and_processor`` and
``run_generation`` (infer.py), BF16, eager attention (its CLI default; the model refuses SDPA; no FlashAttention 2 build on aarch64 needed). Started by the app
under its memory guard (the process name carries "gms-worker").
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--jobs", required=True)
    ap.add_argument("--result", required=True)
    ap.add_argument("--steps", type=int, default=None)
    a = ap.parse_args()
    src = os.environ.get("MING_SRC") or str(Path.home() / "src/Ming-Image")
    sys.path.insert(0, src)
    import torch
    from infer import load_model_and_processor, run_generation
    from inference_profile import load_checkpoint_capabilities

    jobs = json.loads(Path(a.jobs).read_text())
    result = {"jobs": [], "load_s": None}
    t0 = time.monotonic()
    model_dir = Path(a.model)
    profile = load_checkpoint_capabilities(model_dir)
    # CUDA on Linux, Metal (MPS) on a Mac with Apple silicon (GMS_DEVICE overrides)
    device = os.environ.get("GMS_DEVICE") or ("cuda:0" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu")
    args = argparse.Namespace(processor=None, dtype="bfloat16", attn_implementation="eager", device=device,
                              device_map="none", num_gpus=1)
    model, processor = load_model_and_processor(model_dir, args)
    result["load_s"] = round(time.monotonic() - t0, 1)
    sampling = profile.resolve_sampling_parameters(steps=a.steps, cfg=None)
    Path(a.result).write_text(json.dumps(result))
    for job in jobs:
        t1 = time.monotonic()
        try:
            images = run_generation(model, processor, profile, task="text-to-image", prompt=job["prompt"], input_image=None,
                                    resolution=None, width=int(job["width"]), height=int(job["height"]), sampling=sampling,
                                    seed=int(job.get("seed", 42)), num_layers=1, dtype=torch.bfloat16)
            Path(job["out"]).parent.mkdir(parents=True, exist_ok=True)
            images[0].convert("RGB").save(job["out"])
            result["jobs"].append({"out": job["out"], "seconds": round(time.monotonic() - t1, 1), "ok": True})
        except Exception as error:  # noqa: BLE001 - one bad job is reported, the rest go on
            result["jobs"].append({"out": job["out"], "seconds": round(time.monotonic() - t1, 1), "ok": False,
                                   "error": f"{type(error).__name__}: {str(error)[:300]}"})
        if device.startswith("cuda"):
            result["peak_gpu_gib"] = round(torch.cuda.max_memory_allocated() / 2**30, 1)
        elif device == "mps":
            result["peak_gpu_gib"] = round(torch.mps.driver_allocated_memory() / 2**30, 1)
        Path(a.result).write_text(json.dumps(result))


if __name__ == "__main__":
    main()
