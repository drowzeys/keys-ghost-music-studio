#!/usr/bin/env bash
# Applies Ghost Music Studio's small patches to an ACE Music V1 Flash checkout (Apache-2.0 code), idempotently:
#   ace-reference-slot.patch  the Reference slot of Flash's prompt takes music tokens (a sound reference) instead of "none"
# Restart ACE Music afterwards (scripts/ace.sh stop && scripts/ace.sh start).
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
ACE_SRC="${ACE_SRC:-$HOME/src/ACE-Music-V1-Flash}"
cd "$ACE_SRC"
for p in "$HERE"/patches/*.patch; do
  if git apply --reverse --check "$p" 2>/dev/null; then echo "already applied: $(basename "$p")"; else git apply "$p"; echo "applied: $(basename "$p")"; fi
done
