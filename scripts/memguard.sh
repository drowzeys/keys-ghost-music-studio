#!/usr/bin/env bash
# MemAvailable kill-guard for Ghost Music Studio's model processes (ACE Music's service and workers, and any
# render worker this app starts). Reads /proc/meminfo every second; under GMS_GUARD_GIB (default 20) GiB available it
# kills every process whose command line names one of the guarded patterns and logs why. One guard per app.
set -u
FLOOR_GIB="${GMS_GUARD_GIB:-20}"
LOG="${GMS_GUARD_LOG:-$(dirname "$0")/../data/logs/memguard.log}"
PATTERNS="${GMS_GUARD_PATTERNS:-acemusic|gms-worker|ghost-music-studio/workers/}"
mkdir -p "$(dirname "$LOG")"
floor_kb=$((FLOOR_GIB * 1024 * 1024))
echo "$(date -Is) guard up: floor ${FLOOR_GIB} GiB, patterns '${PATTERNS}'" >> "$LOG"
while true; do
  avail=$(awk '/^MemAvailable:/ {print $2}' /proc/meminfo)
  if [ "${avail:-0}" -lt "$floor_kb" ]; then
    pids=$(pgrep -u "$(id -u)" -f -- "$PATTERNS" | grep -v "^$$\$" || true)
    if [ -n "$pids" ]; then
      echo "$(date -Is) MemAvailable $((avail / 1024 / 1024)) GiB < ${FLOOR_GIB} GiB: killing $(echo $pids | tr '\n' ' ')" >> "$LOG"
      kill -9 $pids 2>/dev/null
      sleep 3; "$(dirname "$0")/reap_orphans.sh" >> "$LOG" 2>&1
    fi
    sleep 5
  fi
  sleep 1
done
