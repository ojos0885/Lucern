#!/usr/bin/env bash
# Render one DeepTutor page with Edge headless and write a PNG.
# Usage: shoot.sh <url> <out.png> [width] [height] [virtual-time-ms]
set -u
URL="$1"
OUT="$2"
W="${3:-1280}"
H="${4:-860}"
VT="${5:-2500}"
ROOT="/c/Users/gao/Documents/deepseek-harness/default-workspace"
EDGE="/c/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
PROFILE="$ROOT/scratch/edge-profile"

mkdir -p "$ROOT/scratch/capture" "$PROFILE"

"$EDGE" \
  --headless=new \
  --disable-gpu \
  --no-sandbox \
  --disable-crash-reporter \
  --disable-breakpad \
  --disable-dev-shm-usage \
  --no-first-run \
  --no-default-browser-check \
  --hide-scrollbars \
  --force-device-scale-factor=1 \
  --user-data-dir="$PROFILE" \
  --window-size="$W,$H" \
  --virtual-time-budget="$VT" \
  --screenshot="$OUT" \
  "$URL" 2>&1 | tail -3
