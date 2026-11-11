#!/usr/bin/env bash
# Launch from KDE without opening a terminal.
set -euo pipefail
APP_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$APP_DIR"
if [[ -x "$APP_DIR/.venv/bin/python" ]]; then
  exec "$APP_DIR/.venv/bin/python" "$APP_DIR/simple_audio_recorder.py" "$@"
fi
exec python3 "$APP_DIR/simple_audio_recorder.py" "$@"
