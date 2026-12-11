#!/usr/bin/env bash
# Capture frames of the splash decode at fixed timestamps: shot-frames.sh <theme> <outdir>
set -u
ROOT="/c/Users/gao/Documents/deepseek-harness/default-workspace"
THEME="${1:-dark}"
OUTDIR="${2:-$ROOT/scratch/capture/frames-$THEME}"
cd "$ROOT/deeptutor-home/desktop" || exit 1
mkdir -p "$OUTDIR"

PORT=$((18300 + RANDOM % 200))
SPLASH_PORT=$PORT SPLASH_THEME=$THEME DEEPTUTOR_HOME="$ROOT/deeptutor-home" SPLASH_IDLE_SECONDS=0 \
  python splash-server.py > /dev/null 2>&1 &
SERVER=$!
sleep 2

if ! curl -s --max-time 2 "http://127.0.0.1:$PORT/" | grep -q 'data-bg='; then
  echo "port $PORT is not the splash page"; kill $SERVER 2>/dev/null; exit 1
fi

for t in 0 200 500 800 1100 1400 1700 2000 2400; do
  bash "$ROOT/scratch/shoot.sh" \
    "http://127.0.0.1:$PORT/?hold=1&mock=1&at=$t" \
    "$OUTDIR/frame-$t.png" 1280 860 900 > /dev/null 2>&1
  echo "frame $t"
done

kill $SERVER 2>/dev/null
wait $SERVER 2>/dev/null
ls "$OUTDIR"
