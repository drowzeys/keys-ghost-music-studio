#!/bin/bash
# The listening model's env: a tiny overlay on ACE Music's own venv (its torch + transformers), plus accelerate.
# Weights: hf download ACE-Music/acestep-captioner --local-dir "$GMS_LISTEN_MODELS/acestep-captioner"
set -e
HERE="$(cd "$(dirname "$0")/.." && pwd)"
ACE_VENV="${ACEMUSIC_VENV:-$HOME/src/ACE-Music-V1-Flash/.venv}"
PY="$(readlink -f "$ACE_VENV/bin/python")"
uv venv -q --python "$PY" "$HERE/.venv-listen"
SP="$("$ACE_VENV/bin/python" -c 'import site; print(site.getsitepackages()[0])')"
VSP="$("$HERE/.venv-listen/bin/python" -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')"
echo "$SP" > "$VSP/ace_venv.pth"
uv pip install -q --python "$HERE/.venv-listen/bin/python" --no-deps accelerate
"$HERE/.venv-listen/bin/python" -c "import torch, transformers, accelerate; print('listen env:', torch.__version__, transformers.__version__)"
