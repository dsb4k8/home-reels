#!/bin/bash
# Double-click in Finder to start Home Studio and open it in your browser.
# This Terminal window is the server: close it (or press Ctrl+C) to stop.
cd "$(dirname "$0")" || exit 1
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
PY="$(command -v python3)"
if [ -z "$PY" ]; then
  echo "Home Studio needs Python 3. Install it with: brew install python"
  read -r -p "Press Return to close." _
  exit 1
fi
for tool in ffmpeg ffprobe; do
  command -v "$tool" >/dev/null || echo "Note: $tool isn't installed (brew install ffmpeg). Only mp4/mov/webm will play."
done
printf '\e]0;Home Studio\a'
exec "$PY" server.py --open "$@"
