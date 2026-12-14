"""Real-time factor of Magenta RealTime (Google DeepMind) on this machine, through JAX (CUDA) or MLX (Apple silicon,
MRT_BACKEND=mlx): warm generation, per 40 ms frame. RTF = compute time / audio time (under 1.0 = faster than real time).

    MRT_HOME=<dir with resources/ and checkpoints/> [MRT_BACKEND=mlx] python workers/mrt_bench.py mrt3_base [seconds]
"""
import os, sys, time
os.environ.setdefault("XLA_PYTHON_CLIENT_PREALLOCATE", "false")
from magenta_rt import paths
paths.set_magenta_home(os.environ["MRT_HOME"])
from magenta_rt.config import MUSICCOCA
import mrt_backend

MLX = os.environ.get("MRT_BACKEND", "jax") == "mlx"

size = sys.argv[1] if len(sys.argv) > 1 else "mrt3_base"
seconds = float(sys.argv[2]) if len(sys.argv) > 2 else 4.0
a2a = size.startswith("mrt3")
cfg = {"musiccoca": 1.4, "audio": 0.6, "role": 3.6} if a2a else {"musiccoca": 3.0, "notes": 0.1, "drums": 1.0}
t0 = time.time()
mrt = mrt_backend.load(size, temperature=1.0, top_k=30, cfg_scales=cfg)
if MLX:
    import mlx.core as mx
    where = f"MLX on {mx.default_device()}"
else:
    import jax
    where = str(jax.devices())
print(f"{size}: loaded in {time.time() - t0:.1f}s on {where}", flush=True)
emb = mrt.embed_style("warm flute melody", use_mapper=True)
frames = int(seconds * 25)
for run in ("cold (compile)", "warm", "warm"):
    t = time.time()
    wav, state = mrt.generate(conditioning={MUSICCOCA.key: emb}, frames=frames)
    el = time.time() - t
    print(f"{run}: {frames} frames ({seconds:.0f} s audio) in {el:.2f}s -> {el / frames * 1000:.1f} ms/frame, RTF {el / seconds:.2f}", flush=True)
# streaming-style, one chunk at a time carrying state (how a live mode calls it): two warm-up chunks (compile for the
# chunk's shape), then timed chunks
for chunk in (25, 10, 5):  # 1 s, 400 ms, 200 ms
    st = None
    for _ in range(2):
        wav, st = mrt.generate(conditioning={MUSICCOCA.key: emb}, frames=chunk, state=st)
    n = max(5, 250 // chunk)
    t = time.time(); worst = 0
    for _ in range(n):
        t1 = time.time()
        wav, st = mrt.generate(conditioning={MUSICCOCA.key: emb}, frames=chunk, state=st)
        worst = max(worst, time.time() - t1)
    el = time.time() - t
    print(f"streaming {n} x {chunk * 40} ms chunks (warm): {el:.2f}s for {n * chunk / 25:.1f}s audio -> RTF {el / (n * chunk / 25):.2f}, "
          f"worst chunk {worst * 1000:.0f} ms", flush=True)
if MLX:
    print("peak Metal memory:", round(mx.get_peak_memory() / 2**30, 2), "GiB")
else:
    stats = jax.devices()[0].memory_stats() or {}
    print("peak GPU bytes in use:", round(stats.get("peak_bytes_in_use", 0) / 2**30, 1), "GiB")
