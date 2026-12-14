# Small portable helpers for this app's scripts (Linux and macOS), sourced, not run.

now() { date '+%Y-%m-%dT%H:%M:%S%z'; }

# the working directory of a process (Linux: /proc; macOS: lsof)
cwd_of() {
  if [ -e "/proc/$1/cwd" ]; then readlink "/proc/$1/cwd" 2>/dev/null
  else lsof -a -p "$1" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p' | head -1; fi
}

# replaces the shell with the command in its own process group (same pid), so the whole tree can be stopped with kill -- -PID (macOS has no setsid)
detach() {
  if command -v setsid >/dev/null 2>&1; then exec setsid "$@"
  else exec perl -e 'setpgrp(0, 0); exec @ARGV or die "exec $ARGV[0]: $!"' -- "$@"; fi
}

# memory the machine can still give, in KiB (Linux: MemAvailable; macOS: free + inactive + speculative + purgeable pages)
avail_kb() {
  if [ -r /proc/meminfo ]; then awk '/^MemAvailable:/ {print $2}' /proc/meminfo
  else vm_stat | awk '/page size of/ {ps = $8} /^Pages (free|inactive|speculative|purgeable):/ {gsub(/\./, "", $NF); s += $NF}
                      END {printf "%d\n", s * ps / 1024}'; fi
}

total_kb() {
  if [ -r /proc/meminfo ]; then awk '/^MemTotal:/ {print $2}' /proc/meminfo
  else echo $(( $(sysctl -n hw.memsize) / 1024 )); fi
}

# the memory guard's floor in GiB: GMS_GUARD_GIB, else 20 on machines with 96 GiB or more (a DGX Spark shows ~120), else an eighth (at least 2)
guard_floor_gib() {
  if [ -n "${GMS_GUARD_GIB:-}" ]; then echo "$GMS_GUARD_GIB"; return; fi
  local t=$(( $(total_kb) / 1024 / 1024 ))
  if [ "$t" -ge 96 ]; then echo 20; else local f=$(( t / 8 )); [ "$f" -lt 2 ] && f=2; echo "$f"; fi
}
