#!/usr/bin/env bash
# 用无头 chromium 给界面截图，方便本地核对布局。
# 用法: tools/shot.sh <url> <输出png> [宽] [高]
set -euo pipefail
URL="$1"
OUT="$2"
W="${3:-1000}"
H="${4:-680}"

export HOME="${HOME:-/tmp/chrhome}"
export XDG_CONFIG_HOME="${XDG_CONFIG_HOME:-/tmp/chrhome/.config}"
export XDG_CACHE_HOME="${XDG_CACHE_HOME:-/tmp/chrhome/.cache}"
mkdir -p "$XDG_CONFIG_HOME" "$XDG_CACHE_HOME" /tmp/chr-data

chromium \
  --headless=new \
  --disable-gpu \
  --no-sandbox \
  --disable-dev-shm-usage \
  --disable-crash-reporter \
  --disable-breakpad \
  --no-first-run \
  --hide-scrollbars \
  --force-device-scale-factor=2 \
  --user-data-dir=/tmp/chr-data \
  --virtual-time-budget=4000 \
  --window-size="${W},${H}" \
  --screenshot="$OUT" \
  "$URL" 2>/dev/null || true

ls -la "$OUT"
