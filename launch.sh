#!/usr/bin/env bash
# Run the installed app with Arch Linux system Python.
set -euo pipefail
APP_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
exec /usr/bin/python3 "$APP_DIR/simple_audio_recorder.py" "$@"
