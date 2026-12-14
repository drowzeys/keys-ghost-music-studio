#!/usr/bin/env bash
# Ghost Music Studio on a Mac with Apple silicon: installs what the app runs on, with uv, under GMS_MODELS_HOME
# (default ~/ghost-music-studio-models). Nothing needs sudo; nothing outside this checkout and that folder is written
# (uv itself goes to ~/.local/bin when it is missing).
#
#   scripts/setup-mac.sh [all|app|ffmpeg|ace|brain|magenta]...     (default: all)
#
#   app      the app's own .venv (FastAPI)
#   ffmpeg   static ffmpeg + ffprobe (macOS arm64 builds from ffmpeg.martin-riedl.de) when none is on PATH
#   ace      ACE Music V1 Flash: source at its release tag with `uv sync --extra mlx`, the release's prebuilt
#            `acemusic` program, this app's patch, and the MLX model set (`acemusic download`: lm-mlx-4bit, drafter,
#            dit, decoder; 10.1 GiB)
#   brain    mlx-lm in .venv-brain; the model (GMS_BRAIN_MLX_MODEL) is fetched into the Hugging Face cache on first use
#   magenta  Magenta RealTime 2 with its MLX backend in .venv-mrt, and mrt2_small + its resources (2.5 GiB)
#
# Every download first checks that GMS_DISK_FLOOR_GIB (default 25) GiB stay free afterwards.
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
cd "$HERE"
[ -f "$HERE/local.env" ] && { set -a; . "$HERE/local.env"; set +a; }
[ "$(uname -s)-$(uname -m)" = Darwin-arm64 ] || { echo "setup-mac.sh is for macOS on Apple silicon"; exit 2; }

M="${GMS_MODELS_HOME:-$HOME/ghost-music-studio-models}"
FLOOR="${GMS_DISK_FLOOR_GIB:-25}"
ACE_TAG="${ACE_TAG:-v0.2.0}"
ACE_SRC="${ACE_SRC:-$M/src/ACE-Music-V1-Flash}"
ACE_MODELS="${ACE_MODELS:-$M/ace-music-v1-flash}"
MRT_HOME="${GMS_MRT_HOME:-$M/magenta-rt/mrt2}"
MRT_SRC="${GMS_MRT_SRC:-}"   # a magenta-realtime checkout to install from; empty: the release on PyPI
export UV_CACHE_DIR="${UV_CACHE_DIR:-$M/uv-cache}"
mkdir -p "$M/bin" "$UV_CACHE_DIR"
export PATH="$M/bin:$HOME/.local/bin:$PATH"

free_gib() { df -g "$M" | awk 'NR == 2 {print $4}'; }
room() {  # MiB about to be written, what for
  local free; free=$(df -m "$M" | awk 'NR == 2 {print $4}')
  if [ $((free - $1)) -lt $((FLOOR * 1024)) ]; then
    echo "not enough disk for $2: $((free / 1024)) GiB free, it needs about $(($1 / 1024 + 1)) GiB and $FLOOR GiB must stay free (GMS_DISK_FLOOR_GIB)"
    exit 1
  fi
  echo "disk: $((free / 1024)) GiB free, $2 takes about $(( ($1 + 1023) / 1024 )) GiB"
}

ensure_uv() {
  command -v uv >/dev/null && return
  echo "installing uv into ~/.local/bin"; curl -LsSf https://astral.sh/uv/install.sh | env UV_NO_MODIFY_PATH=1 sh
}

step_app() {
  ensure_uv
  uv sync --python 3.12 --group dev
}

step_ffmpeg() {
  if command -v ffmpeg >/dev/null && command -v ffprobe >/dev/null; then echo "ffmpeg: $(command -v ffmpeg)"; return; fi
  room 200 "ffmpeg"
  local page tmp tool url
  page=$(curl -fsSL https://ffmpeg.martin-riedl.de/)
  tmp=$(mktemp -d)
  for tool in ffmpeg ffprobe; do
    url=$(printf '%s' "$page" | grep -o "href=\"/download/macos/arm64/[^\"]*/$tool.zip\"" | head -1 | cut -d'"' -f2)
    [ -n "$url" ] || { echo "no macOS arm64 $tool build listed at ffmpeg.martin-riedl.de"; exit 1; }
    curl -fsSL -o "$tmp/$tool.zip" "https://ffmpeg.martin-riedl.de$url"
    curl -fsSL -o "$tmp/$tool.zip.sha256" "https://ffmpeg.martin-riedl.de$url.sha256"
    [ "$(awk '{print $1}' "$tmp/$tool.zip.sha256")" = "$(shasum -a 256 "$tmp/$tool.zip" | awk '{print $1}')" ] || { echo "$tool: checksum mismatch"; exit 1; }
    unzip -o -q "$tmp/$tool.zip" -d "$M/bin"
    xattr -d com.apple.quarantine "$M/bin/$tool" 2>/dev/null || true
  done
  rm -rf "$tmp"; "$M/bin/ffmpeg" -hide_banner -version | head -1
}

step_ace() {
  ensure_uv
  if [ ! -d "$ACE_SRC/.git" ]; then
    room 100 "ACE Music's source"
    git clone --depth 1 --branch "$ACE_TAG" https://github.com/ACE-Music/ACE-Music-V1-Flash.git "$ACE_SRC"
  fi
  room 1500 "ACE Music's MLX environment"
  (cd "$ACE_SRC" && uv sync --frozen --extra mlx)
  ACE_SRC="$ACE_SRC" "$HERE/scripts/apply_ace_patches.sh"
  if [ ! -x "$M/bin/acemusic" ]; then  # the release's program, checked against its published checksum
    local tmp base="https://github.com/ACE-Music/ACE-Music-V1-Flash/releases/download/$ACE_TAG"
    tmp=$(mktemp -d)
    curl -fsSL -o "$tmp/a.tar.gz" "$base/acemusic-darwin-arm64.tar.gz"
    curl -fsSL -o "$tmp/a.sha256" "$base/acemusic-darwin-arm64.tar.gz.sha256"
    [ "$(awk 'NR==1 {print $1}' "$tmp/a.sha256")" = "$(shasum -a 256 "$tmp/a.tar.gz" | awk '{print $1}')" ] || { echo "acemusic: checksum mismatch"; exit 1; }
    tar -xOf "$tmp/a.tar.gz" acemusic > "$M/bin/acemusic"; chmod 755 "$M/bin/acemusic"; rm -rf "$tmp"
  fi
  "$M/bin/acemusic" --version
  local need; need=$("$M/bin/acemusic" download --models "$ACE_MODELS" --dry-run --json 2>/dev/null |
    python3 -c 'import json,sys; print(-(-json.load(sys.stdin).get("remaining_bytes", 0) // 2**20))' 2>/dev/null || echo 10400)
  if [ "$need" -gt 0 ]; then room "$need" "ACE Music's MLX models"; fi
  "$M/bin/acemusic" download --models "$ACE_MODELS"
}

step_brain() {
  ensure_uv
  room 500 "mlx-lm"
  uv venv --allow-existing --python 3.12 .venv-brain
  uv pip install --python .venv-brain/bin/python "mlx-lm>=0.31"
  echo "the brain's model (${GMS_BRAIN_MLX_MODEL:-chosen from the memory of this Mac by scripts/brain-mlx.sh}) downloads on first start"
}

step_magenta() {
  ensure_uv
  room 1000 "Magenta RealTime's MLX environment"
  uv venv --allow-existing --python 3.12 .venv-mrt
  if [ -n "$MRT_SRC" ]; then uv pip install --python .venv-mrt/bin/python -e "$MRT_SRC[mlx]"
  else uv pip install --python .venv-mrt/bin/python "magenta-rt[mlx]"; fi
  if [ ! -f "$MRT_HOME/checkpoints/mrt2_small.safetensors" ]; then
    room 2600 "Magenta RealTime 2 small"
    .venv-mrt/bin/python - "$MRT_HOME" <<'PY'
import sys
from huggingface_hub import snapshot_download
snapshot_download("google/magenta-realtime-2", revision="mrt2-2.1.0", local_dir=sys.argv[1],
                  allow_patterns=["checkpoints/mrt2_small.safetensors", "resources/*"])
PY
  fi
  du -sh "$MRT_HOME"
}

steps=("$@"); [ ${#steps[@]} -eq 0 ] && steps=(all)
for s in "${steps[@]}"; do
  case "$s" in
    all) step_app; step_ffmpeg; step_ace; step_brain; step_magenta ;;
    app|ffmpeg|ace|brain|magenta) "step_$s" ;;
    *) echo "unknown step: $s (all|app|ffmpeg|ace|brain|magenta)"; exit 2 ;;
  esac
done
echo "disk left: $(free_gib) GiB"
