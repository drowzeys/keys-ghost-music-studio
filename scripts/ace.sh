#!/usr/bin/env bash
# ACE Music V1 Flash's service (acemusic) for Ghost Music Studio: start | stop | status.
# Built from source (github.com/ACE-Music/ACE-Music-V1-Flash): ACE_SRC holds the checkout with its .venv
# (uv sync --extra pytorch --extra vllm) and target/release/acemusic (cargo build --release --locked).
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
ACE_SRC="${ACE_SRC:-$HOME/src/ACE-Music-V1-Flash}"
ACE_MODELS="${ACE_MODELS:-$HOME/models/ace-music-v1-flash}"
ACE_OUT="${ACE_OUT:-$HERE/data/ace}"
ACE_PORT="${ACE_PORT:-23765}"
BIN="$ACE_SRC/target/release/acemusic"
export ACEMUSIC_PYTHON="${ACEMUSIC_PYTHON:-$ACE_SRC/.venv/bin/python}"
export ACEMUSIC_HOST="http://127.0.0.1:$ACE_PORT"
DRAFTER="$ACE_MODELS/lm/.acemusic/drafter"
case "${1:-status}" in
  start)
    if curl -sf -m 2 "$ACEMUSIC_HOST/api/identity" >/dev/null; then
      if curl -s -m 3 "$ACEMUSIC_HOST/api/info" | grep -q '"readiness":"failed"'; then
        echo "ACE Music is up but its models failed to load: restarting it"; "$BIN" service stop || true
      else echo "ACE Music already up at $ACEMUSIC_HOST"; exit 0; fi
    fi
    "$HERE/scripts/reap_orphans.sh" || true
    # on a DGX Spark the GPU's free memory excludes the page cache: drop the cached pages of the big model files this
    # app reads (ACE's own, the cover and live models) so the new CUDA processes can start (no root needed)
    IFS=: read -r -a extra <<< "${GMS_EVICT_EXTRA:-$HOME/models/ming-image-0.2-design:$HOME/models/magenta-rt}"  # colon-separated
    python3 "$HERE/scripts/evict_cache.py" "$ACE_MODELS" "${extra[@]}" 2>/dev/null || true
    args=(--models "$ACE_MODELS" --out "$ACE_OUT" --port "$ACE_PORT" --backend pytorch --lm-backend vllm
          --gpu-memory-utilization "${ACE_GMU:-0.3}" --kv-cache-memory-bytes "${ACE_KV_BYTES:-4294967296}")
    # the DSpark music drafter, reduced to the music vocabulary (acemusic.backend.pytorch.lm_reduce_drafter)
    if [ "${ACE_DRAFTER:-1}" = 1 ] && [ -f "$DRAFTER/model.safetensors" ]; then args+=(--drafter "$DRAFTER"); fi
    mkdir -p "$ACE_OUT"
    "$BIN" service start "${args[@]}"
    ;;
  stop) "$BIN" service stop || true; sleep 2; "$HERE/scripts/reap_orphans.sh" || true ;;
  status) curl -s -m 3 "$ACEMUSIC_HOST/api/info" || echo '{"readiness":"down"}'; echo ;;
  *) echo "usage: $0 start|stop|status"; exit 2 ;;
esac
