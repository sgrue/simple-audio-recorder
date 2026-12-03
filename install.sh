#!/usr/bin/env bash
# Arch Linux: install app files using distribution-provided Python packages.
set -euo pipefail
SOURCE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
APP_DIR="$DATA_HOME/simple-audio-recorder"
PYTHON=/usr/bin/python3

if [[ ! -x "$PYTHON" ]]; then
  echo 'Missing /usr/bin/python3. Install the Arch Linux python package.' >&2
  exit 1
fi
if ! command -v pactl >/dev/null 2>&1; then
  echo 'Missing pactl. Install the Arch Linux libpulse package.' >&2
  exit 1
fi
if ! "$PYTHON" - <<'PYCODE'
from PySide6.QtWidgets import QApplication
import gi
gi.require_version('Gst', '1.0')
from gi.repository import Gst
Gst.init(None)
required = ('pulsesrc', 'audiomixer', 'level', 'audioconvert',
            'audioresample', 'capsfilter', 'queue',
            'lamemp3enc', 'vorbisenc', 'oggmux', 'filesink')
missing = [name for name in required if Gst.ElementFactory.find(name) is None]
if missing:
    raise SystemExit('Missing GStreamer elements: ' + ', '.join(missing))
PYCODE
then
  echo 'Missing Python bindings or GStreamer elements. Install Arch packages listed in README.md.' >&2
  exit 1
fi

mkdir -p -- "$APP_DIR"
install -m 644 "$SOURCE_DIR/simple_audio_recorder.py" "$APP_DIR/simple_audio_recorder.py"
install -m 755 "$SOURCE_DIR/launch.sh" "$APP_DIR/launch.sh"
# Remove legacy files left by versions that used pip and virtual environments.
rm -f -- "$APP_DIR/requirements.txt" "$APP_DIR/.python-interpreter"
if [[ -d "$APP_DIR/.venv" && ! -L "$APP_DIR/.venv" ]]; then
  rm -rf -- "$APP_DIR/.venv"
fi
printf 'Installed Simple Audio Recorder 1.2.10 to: %s\n' "$APP_DIR"
printf 'Optional KDE registration: ./install-kde-launcher.sh\n'
