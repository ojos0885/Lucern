#!/usr/bin/env bash
# Usage: shot-splash.sh <out.png> [theme] [extra-query]
set -u
ROOT="/c/Users/gao/Documents/deepseek-harness/default-workspace"
cd "$ROOT/deeptutor-home/desktop" || exit 1

OUT="$1"
THEME="${2:-dark}"
EXTRA="${3:-}"
PORT=$((18100 + RANDOM % 200))

SPLASH_PORT=$PORT SPLASH_THEME=$THEME DEEPTUTOR_HOME="$ROOT/deeptutor-home" SPLASH_IDLE_SECONDS=0 \
  python splash-server.py > /dev/null 2>&1 &
SERVER=$!
sleep 2

if ! curl -s --max-time 2 "http://127.0.0.1:$PORT/" | grep -q 'data-bg='; then
  echo "port $PORT is not the splash page"; kill $SERVER 2>/dev/null; exit 1
fi

bash "$ROOT/scratch/shoot.sh" "http://127.0.0.1:$PORT/?still=1&hold=1&mock=1&$EXTRA" \
  "$OUT" 1280 860 2600

kill $SERVER 2>/dev/null
wait $SERVER 2>/dev/null
ls -la "$OUT"
