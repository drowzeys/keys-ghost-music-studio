#!/usr/bin/env bash
# Ghost Music Studio: start | stop | status | restart
#   start: the memory kill-guard, ACE Music's service (scripts/ace.sh), the voice server, the app (GMS_PORT, default 8790);
#          on a Mac also the Ghost's brain (scripts/brain-mlx.sh) unless GMS_BRAIN_URL or GMS_BRAIN=off is set
#   stop:  the app, the brain, the voice server and ACE Music (the guard stays until "stop all")
# Linux (DGX Spark) and macOS on Apple silicon (installed with scripts/setup-mac.sh); see README "Run on a Mac".
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
cd "$HERE"
. "$HERE/scripts/lib.sh"
# optional machine-specific settings (model paths etc.), kept out of git
[ -f "$HERE/local.env" ] && { set -a; . "$HERE/local.env"; set +a; }
MAC=0; [ "$(uname -s)" = Darwin ] && MAC=1
if [ "$MAC" = 1 ]; then
  M="${GMS_MODELS_HOME:-$HOME/ghost-music-studio-models}"
  export PATH="$M/bin:$PATH"  # ffmpeg / ffprobe from setup-mac.sh
  export GMS_MRT_HOME="${GMS_MRT_HOME:-$M/magenta-rt/mrt2}" ACE_MODELS="${ACE_MODELS:-$M/ace-music-v1-flash}"
  # the Ghost's brain: mlx-lm on this Mac, unless another brain is named
  if [ -z "${GMS_BRAIN_URL:-}" ] && [ "${GMS_BRAIN:-}" != off ] && [ -x .venv-brain/bin/python ]; then
    BRAIN_MLX=1
    export GMS_BRAIN_URL="http://127.0.0.1:${GMS_BRAIN_PORT:-8791}/v1" GMS_BRAIN_MODEL="$(scripts/brain-mlx.sh --model)"
  fi
fi
BRAIN_MLX="${BRAIN_MLX:-0}"
PORT="${GMS_PORT:-8790}"
# local addresses only; to reach it from other devices put an https proxy in front (e.g. `tailscale serve --https=8447 http://127.0.0.1:18447`)
BIND="${GMS_BIND:-127.0.0.1:$PORT,127.0.0.1:18447}"
VOICE_PORT="${GMS_VOICE_PORT:-8198}"
LOGS="$HERE/data/logs"; mkdir -p "$LOGS"
pid_of() { [ -f "$LOGS/$1.pid" ] && kill -0 "$(cat "$LOGS/$1.pid")" 2>/dev/null && cat "$LOGS/$1.pid"; }
start_bg() {  # name, command...
  local name="$1"; shift
  if pid_of "$name" >/dev/null; then echo "$name already running (pid $(pid_of "$name"))"; return; fi
  nohup bash -c '. scripts/lib.sh; detach "$@"' _ "$@" > "$LOGS/$name.log" 2>&1 < /dev/null &
  echo $! > "$LOGS/$name.pid"; echo "$name started (pid $!)"
}
stop_one() { local p; p=$(pid_of "$1") && { kill -- -"$p" 2>/dev/null || kill "$p"; echo "$1 stopped"; }; rm -f "$LOGS/$1.pid"
  [ "$1" = app ] && reap_apps; }
# an app that does not exit on SIGTERM (uvicorn waiting on its background loops) kept its ACE keeper running after a
# restart (12-14: it brought ACE back during a music video's pause); every gms.run from this checkout goes, the hard way
reap_apps() { local q left; for _ in $(seq 1 10); do left=""; for q in $(pgrep -f 'python -m gms\.run' || true); do
    [ "$(cwd_of "$q")" = "$HERE" ] && left="$left $q"; done; [ -z "$left" ] && return 0; sleep 1; done
  for q in $left; do kill -9 "$q" 2>/dev/null && echo "app $q did not stop: killed"; done; }
case "${1:-status}" in
  start)
    start_bg memguard scripts/memguard.sh
    scripts/ace.sh start
    if [ "$BRAIN_MLX" = 1 ]; then start_bg brain scripts/brain-mlx.sh; fi
    if [ -x .venv-voice/bin/python ]; then start_bg voice .venv-voice/bin/python voice/server.py --port "$VOICE_PORT" --device "${GMS_VOICE_DEVICE:-cpu}"; fi
    GMS_BIND="$BIND" start_bg app .venv/bin/python -m gms.run
    for _ in $(seq 30); do curl -sf -m 2 "127.0.0.1:$PORT/api/health" >/dev/null && break; sleep 1; done
    echo "Ghost Music Studio on $BIND"
    ;;
  stop)
    stop_one app; stop_one brain; stop_one voice; scripts/ace.sh stop
    [ "${2:-}" = all ] && stop_one memguard
    ;;
  restart-app) stop_one app; sleep 1; GMS_BIND="$BIND" start_bg app .venv/bin/python -m gms.run ;;
  restart) "$0" stop; "$0" start ;;
  status)
    for n in memguard brain voice app; do printf '%-9s %s\n' "$n" "$(pid_of $n >/dev/null && echo "up (pid $(pid_of $n))" || echo down)"; done
    curl -s -m 5 "127.0.0.1:$PORT/api/health" || echo "app not answering"; echo
    ;;
  *) echo "usage: $0 start|stop [all]|restart|restart-app|status"; exit 2 ;;
esac
