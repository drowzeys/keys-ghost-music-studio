#!/usr/bin/env bash
# Kills processes this app started whose parent died: vLLM renames ACE Music's engine process "VLLM::EngineCore", so
# the memory guard's command-line patterns miss it, and when ACE's service is killed the engine lives on, re-parented to
# systemd, holding ~10 GB of GPU memory (found 12-12, 8 h old). Only processes whose working directory is this app's
# folder and whose parent is the user's systemd / launchd (or init) are touched.
HERE="$(cd "$(dirname "$0")/.." && pwd)"
. "$HERE/scripts/lib.sh"
for pid in $(pgrep -u "$(id -u)" -f '^VLLM::EngineCore|-m acemusic\.' ); do
  [ "$(cwd_of "$pid")" = "$HERE" ] || continue
  ppid=$(ps -o ppid= -p "$pid" | tr -d ' ')
  pcomm=$(basename "$(ps -o comm= -p "$ppid" 2>/dev/null)" 2>/dev/null)
  case "$pcomm" in systemd|init|launchd|"") echo "$(now) reaping orphan $pid ($(ps -o args= -p "$pid" | cut -c1-60))"; kill "$pid"; sleep 2; kill -9 "$pid" 2>/dev/null ;; esac
done
