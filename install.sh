#!/usr/bin/env bash
# Install/update application files and Python dependencies, without desktop integration.
set -euo pipefail
SOURCE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
APP_DIR="$DATA_HOME/simple-audio-recorder"

for executable in python3 pactl; do
  if ! command -v "$executable" >/dev/null 2>&1; then
    echo "Missing $executable. Install the system packages listed in README.md." >&2
    exit 1
  fi
done

mkdir -p "$APP_DIR"
install -m 644 "$SOURCE_DIR/simple_audio_recorder.py" "$APP_DIR/simple_audio_recorder.py"
install -m 644 "$SOURCE_DIR/requirements.txt" "$APP_DIR/requirements.txt"
install -m 755 "$SOURCE_DIR/launch.sh" "$APP_DIR/launch.sh"

if [[ ! -x "$APP_DIR/.venv/bin/python" ]]; then
  python3 -m venv --system-site-packages "$APP_DIR/.venv"
fi
# A previous installation may have disabled system packages.
if [[ -f "$APP_DIR/.venv/pyvenv.cfg" ]]; then
  sed -i 's/^include-system-site-packages = false$/include-system-site-packages = true/' "$APP_DIR/.venv/pyvenv.cfg"
fi
PYTHON="$APP_DIR/.venv/bin/python"
if ! "$PYTHON" -c 'import gi; gi.require_version("Gst", "1.0"); from gi.repository import Gst' 2>/dev/null; then
  echo 'Missing GStreamer Python bindings. Install distro dependencies listed in README.md.' >&2
  exit 1
fi
if ! "$PYTHON" -c 'from PySide6.QtWidgets import QApplication' 2>/dev/null; then
  "$PYTHON" -m pip install -r "$APP_DIR/requirements.txt"
fi
printf 'Installed Simple Audio Recorder 1.1.8 to: %s\n' "$APP_DIR"
printf 'To register it in KDE, run: ./install-kde-launcher.sh\n'
