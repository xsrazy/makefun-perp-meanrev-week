#!/bin/sh
# Idempotent launcher for the Perp Meanrev Capital live bot.
# Required env: RACE_COMMIT8, SECRET_FILE (mode 600, outside the repo),
# BOT_HOME (state/log/pid directory). Safe to run repeatedly: if the
# recorded pid is alive, this exits without starting a second bot.
set -eu
REPO_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
BOT_HOME=${BOT_HOME:-"$REPO_DIR"}
mkdir -p "$BOT_HOME"
PID_FILE="$BOT_HOME/bot.pid"
if [ -f "$PID_FILE" ]; then
  OLD_PID=$(cat "$PID_FILE" 2>/dev/null || true)
  if [ -n "$OLD_PID" ] && kill -0 "$OLD_PID" 2>/dev/null; then
    echo "bot already running pid=$OLD_PID"
    exit 0
  fi
fi
BOT_HOME="$BOT_HOME" nohup python3 "$REPO_DIR/python/bot.py" >>"$BOT_HOME/bot.log" 2>&1 &
echo $! >"$PID_FILE"
echo "bot started pid=$(cat "$PID_FILE")"
