#!/usr/bin/env bash
# Real-time frame capture: shot-live.sh <theme> <outdir> <times...>
set -u
ROOT="/c/Users/gao/Documents/deepseek-harness/default-workspace"
THEME="${1:-dark}"
OUTDIR="${2:-$ROOT/scratch/capture/live-$THEME}"
shift 2 || true
TIMES="${*:-0 300 700 1100 1600 2100}"
EDGE="/c/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
case "$OUTDIR" in /*|[A-Za-z]:*) ;; *) OUTDIR="$ROOT/$OUTDIR" ;; esac
mkdir -p "$OUTDIR"

SPORT=$((18700 + RANDOM % 100))
PORT=$((18800 + RANDOM % 100))
cd "$ROOT/deeptutor-home/desktop" || exit 1
SPLASH_PORT=$SPORT SPLASH_THEME=$THEME DEEPTUTOR_HOME="$ROOT/deeptutor-home" SPLASH_IDLE_SECONDS=0 \
  python splash-server.py > /dev/null 2>&1 &
SERVER=$!
sleep 2
if ! curl -s --max-time 2 "http://127.0.0.1:$SPORT/" | grep -q 'data-bg='; then
  echo "port $SPORT is not the splash page"; kill $SERVER 2>/dev/null; exit 1
fi

"$EDGE" --headless=new --disable-gpu --no-sandbox --disable-crash-reporter \
  --disable-breakpad --no-first-run --hide-scrollbars --force-device-scale-factor=1 \
  --window-size=1280,860 --user-data-dir="$ROOT/scratch/edge-profile" \
  --remote-debugging-port=$PORT about:blank > /dev/null 2>&1 &
BROWSER=$!
sleep 3

python "$ROOT/scratch/frames-cdp.py" $PORT \
  "http://127.0.0.1:$SPORT/?hold=1&mock=1" "$OUTDIR" $TIMES

kill $BROWSER 2>/dev/null
kill $SERVER 2>/dev/null
wait $BROWSER 2>/dev/null
wait $SERVER 2>/dev/null
ls "$OUTDIR"
