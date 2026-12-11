#!/usr/bin/env bash
# Trigger a DOM event through CDP and capture frames.
# Usage: cdp-shot.sh <url> <outdir> <snippet> <offsets...>
set -u
ROOT="/c/Users/gao/Documents/deepseek-harness/default-workspace"
URL="$1"; OUTDIR="$2"; SNIPPET="$3"; shift 3
OFFSETS="${*:-0 80 180 360}"
EDGE="/c/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"

case "$OUTDIR" in /*|[A-Za-z]:*) ;; *) OUTDIR="$ROOT/$OUTDIR" ;; esac
mkdir -p "$OUTDIR"
PROFILE="$(mktemp -d "$ROOT/scratch/prof-XXXXXX")"
PORT=$((20000 + RANDOM % 2000))

"$EDGE" --headless=new --disable-gpu --no-sandbox --disable-crash-reporter --disable-breakpad \
  --no-first-run --hide-scrollbars --force-device-scale-factor=1 --window-size=${WIDTH:-1280},${HEIGHT:-860} \
  --user-data-dir="$PROFILE" --remote-debugging-port=$PORT about:blank >/dev/null 2>&1 &
BROWSER=$!

for _ in $(seq 1 30); do
  if curl -s --max-time 1 "http://127.0.0.1:$PORT/json/version" >/dev/null 2>&1; then break; fi
  sleep 0.5
done

python "$ROOT/scratch/reveal-frames.py" "$PORT" "$URL" "$OUTDIR" "$SNIPPET" $OFFSETS
STATUS=$?

kill $BROWSER 2>/dev/null
sleep 0.3
rm -rf "$PROFILE" 2>/dev/null
exit $STATUS
