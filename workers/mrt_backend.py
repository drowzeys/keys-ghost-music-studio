"""Loads Magenta RealTime (Google DeepMind) through the backend this machine runs: JAX on a CUDA machine, MLX on a
Mac with Apple silicon (``MRT_BACKEND=jax|mlx``; the app sets it). Both expose the same embed_style / generate calls.
``MRT_BITS`` (MLX only): 4 or 8 quantizes the transformer as it loads; unset keeps the released precision."""
import os


def load(size: str, **kw):
    if os.environ.get("MRT_BACKEND", "jax") == "mlx":
        from magenta_rt import MagentaRTMlx
        bits = int(os.environ["MRT_BITS"]) if os.environ.get("MRT_BITS") else None
        return MagentaRTMlx(size=size, bits=bits, **kw)
    from magenta_rt import MagentaRTJax
    return MagentaRTJax(size=size, **kw)
