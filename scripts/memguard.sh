#!/usr/bin/env bash
# Memory kill-guard for Ghost Music Studio's model processes (ACE Music's service and workers, the Mac brain, and any
# render worker this app starts). Reads the machine's available memory every second (Linux: MemAvailable; macOS:
# vm_stat's free + inactive + speculative + purgeable pages); under the floor (GMS_GUARD_GIB; default 20 GiB on machines
# with 96 GiB or more, an eighth of the memory on smaller ones) it kills every process whose command line names one of
# the guarded patterns and logs why. One guard per app.
set -u
. "$(dirname "$0")/lib.sh"
FLOOR_GIB="$(guard_floor_gib)"
LOG="${GMS_GUARD_LOG:-$(dirname "$0")/../data/logs/memguard.log}"
PATTERNS="${GMS_GUARD_PATTERNS:-acemusic|gms-worker|ghost-music-studio/workers/|ghost-music-studio/\.venv-brain/}"
mkdir -p "$(dirname "$LOG")"
floor_kb=$((FLOOR_GIB * 1024 * 1024))
echo "$(now) guard up: floor ${FLOOR_GIB} GiB, patterns '${PATTERNS}'" >> "$LOG"
while true; do
  avail=$(avail_kb)
  if [ "${avail:-0}" -lt "$floor_kb" ]; then
    pids=$(pgrep -u "$(id -u)" -f -- "$PATTERNS" | grep -v "^$$\$" || true)
    if [ -n "$pids" ]; then
      echo "$(now) available $((avail / 1024 / 1024)) GiB < ${FLOOR_GIB} GiB: killing $(echo $pids | tr '\n' ' ')" >> "$LOG"
      kill -9 $pids 2>/dev/null
      sleep 3; "$(dirname "$0")/reap_orphans.sh" >> "$LOG" 2>&1
    fi
    sleep 5
  fi
  sleep 1
done
