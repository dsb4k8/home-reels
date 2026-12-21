#!/bin/bash
# Home Studio launcher: start the local server if it isn't running, then open
# the site. Lives at "Home Studio.app/Contents/MacOS/HomeStudio".
set -u
PORT="${HOMESTUDIO_PORT:-8765}"
URL="http://127.0.0.1:${PORT}/"
HERE="$(cd "$(dirname "$0")" && pwd)"
RES="$HERE/../Resources/app"
LOG="$HOME/Library/Logs/HomeStudio.log"
export PATH="/opt/homebrew/bin:/usr/local/bin:/opt/local/bin:/usr/bin:/bin:$PATH"

running() { curl -fsS -m 1 "${URL}api/library" -o /dev/null 2>/dev/null; }

open_site() {
  # Optional: an app-style window with no browser chrome, if you set
  # HOMESTUDIO_APP_WINDOW=1 and have Chrome, Brave or Edge installed.
  if [ "${HOMESTUDIO_APP_WINDOW:-0}" = "1" ]; then
    for b in "Google Chrome" "Brave Browser" "Microsoft Edge"; do
      if open -Ra "$b" 2>/dev/null; then open -na "$b" --args --app="$URL"; return; fi
    done
  fi
  open "$URL"
}

if ! running; then
  PY=""
  for c in /opt/homebrew/bin/python3 /usr/local/bin/python3 /usr/bin/python3; do
    if [ -x "$c" ] && "$c" -c 'import sys; sys.exit(sys.version_info < (3, 8))' 2>/dev/null; then PY="$c"; break; fi
  done
  if [ -z "$PY" ]; then
    osascript -e 'display alert "Home Studio needs Python 3" message "Install it with: brew install python" as warning' >/dev/null 2>&1
    exit 1
  fi
  mkdir -p "$(dirname "$LOG")"
  nohup "$PY" "$RES/server.py" --port "$PORT" >>"$LOG" 2>&1 </dev/null &
  for _ in $(seq 1 50); do running && break; sleep 0.1; done
  if ! running; then
    osascript -e "display alert \"Home Studio didn't start\" message \"See $LOG\" as warning" >/dev/null 2>&1
    exit 1
  fi
fi
open_site
