#!/usr/bin/env bash
# Installs for the current user; no sudo required. Quit the app before updating.
set -euo pipefail
SOURCE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
APP_DIR="$DATA_HOME/simple-audio-recorder"
APPLICATIONS_DIR="$DATA_HOME/applications"
ICON_DIR="$DATA_HOME/icons/hicolor/scalable/apps"

for required in python3 pactl; do
  if ! command -v "$required" >/dev/null 2>&1; then
    echo "Missing $required. Install Python 3 and pulseaudio-utils." >&2
    exit 1
  fi
done
mkdir -p "$APP_DIR" "$APPLICATIONS_DIR" "$ICON_DIR"
install -m 644 "$SOURCE_DIR/simple_audio_recorder.py" "$APP_DIR/simple_audio_recorder.py"
install -m 644 "$SOURCE_DIR/requirements.txt" "$APP_DIR/requirements.txt"
install -m 755 "$SOURCE_DIR/launch.sh" "$APP_DIR/launch.sh"
install -m 644 "$SOURCE_DIR/assets/simple-audio-recorder.svg" "$ICON_DIR/simple-audio-recorder.svg"

if [[ ! -x "$APP_DIR/.venv/bin/python" ]]; then
  python3 -m venv --system-site-packages "$APP_DIR/.venv"
fi
# Upgrade existing venvs if necessary; PyGObject/GStreamer remain distro-managed.
if [[ -f "$APP_DIR/.venv/pyvenv.cfg" ]]; then
  sed -i 's/^include-system-site-packages = false$/include-system-site-packages = true/' "$APP_DIR/.venv/pyvenv.cfg"
fi
if ! "$APP_DIR/.venv/bin/python" -c 'import gi; gi.require_version("Gst", "1.0"); from gi.repository import Gst' 2>/dev/null; then
  echo 'Missing GStreamer Python bindings. See README.md for distro packages.' >&2
  exit 1
fi
"$APP_DIR/.venv/bin/python" -m pip install -r "$APP_DIR/requirements.txt"

cat > "$APPLICATIONS_DIR/simple-audio-recorder.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Version=1.0
Name=Simple Audio Recorder
GenericName=Audio Recorder
Comment=Record microphone and system audio to MP3 or OGG
Exec="$APP_DIR/launch.sh"
TryExec=$APP_DIR/launch.sh
Icon=simple-audio-recorder
Terminal=false
Categories=AudioVideo;Audio;Recorder;
Keywords=Audio;Record;Recording;MP3;OGG;Microphone;
StartupNotify=true
DESKTOP
chmod 644 "$APPLICATIONS_DIR/simple-audio-recorder.desktop"
# Retire the old KDE menu/icon entries without deleting the user's recordings,
# legacy app directory or QSettings preferences.
rm -f "$APPLICATIONS_DIR/quietrec.desktop" "$ICON_DIR/quietrec.svg"
if command -v desktop-file-validate >/dev/null 2>&1; then
  desktop-file-validate "$APPLICATIONS_DIR/simple-audio-recorder.desktop"
fi
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$APPLICATIONS_DIR" || true
fi
if command -v kbuildsycoca6 >/dev/null 2>&1; then
  kbuildsycoca6 >/dev/null 2>&1 || true
elif command -v kbuildsycoca5 >/dev/null 2>&1; then
  kbuildsycoca5 >/dev/null 2>&1 || true
fi
printf '\nSimple Audio Recorder 1.1.6 installed. Search for it in KDE Plasma.\n'
printf 'Installed to: %s\n' "$APP_DIR"
