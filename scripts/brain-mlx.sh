#!/usr/bin/env bash
# The Ghost's brain on a Mac with Apple silicon: mlx-lm's OpenAI-compatible server on 127.0.0.1:GMS_BRAIN_PORT (8791),
# started by serve.sh when no Imagination Studio brain or GMS_BRAIN_URL is set. The model is GMS_BRAIN_MLX_MODEL, else
# chosen from this Mac's memory (a Hugging Face repo id or a local folder; fetched into the Hugging Face cache once).
#
#   scripts/brain-mlx.sh            run the server (foreground)
#   scripts/brain-mlx.sh --model    print the model it would load
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
. "$HERE/scripts/lib.sh"
gib=$(( $(total_kb) / 1024 / 1024 ))
if [ -n "${GMS_BRAIN_MLX_MODEL:-}" ]; then MODEL="$GMS_BRAIN_MLX_MODEL"
elif [ "$gib" -ge 96 ]; then MODEL="mlx-community/Qwen3.8-27B-4bit"        # ~15 GB of weights
else MODEL="mlx-community/Qwen3-4B-Instruct-2507-4bit"; fi                   # ~2.3 GB, for 16 to 64 GB Macs
[ "${1:-}" = --model ] && { echo "$MODEL"; exit 0; }
PORT="${GMS_BRAIN_PORT:-8791}"
exec "$HERE/.venv-brain/bin/python" -m mlx_lm server --model "$MODEL" --host 127.0.0.1 --port "$PORT" \
  --chat-template-args '{"enable_thinking": false}' ${GMS_BRAIN_MLX_ARGS:-}
