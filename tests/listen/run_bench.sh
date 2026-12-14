#!/bin/bash
# one candidate at a time, with its weights' pages dropped while it loads (GB10: CUDA cannot use the page cache)
M="$1"; F="$2"
cd "$(dirname "$0")/../.."
( while true; do timeout 60 python3 scripts/evict_cache.py "$F" >/dev/null 2>&1; sleep 10; done ) &
EV=$!
.venv-listen/bin/python -u tests/listen/bench.py run "$M"; rc=$?
kill $EV 2>/dev/null
echo "rc=$rc"
