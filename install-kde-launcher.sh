#!/usr/bin/env bash
# Register an already installed Simple Audio Recorder in the KDE/desktop application menu.
# Does not install Python packages, GStreamer packages, or application code.
set -euo pipefail
SOURCE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
APP_DIR="$DATA_HOME/simple-audio-recorder"
APPLICATIONS_DIR="$DATA_HOME/applications"
ICON_DIR="$DATA_HOME/icons/hicolor/scalable/apps"

if [[ ! -x "$APP_DIR/launch.sh" ]]; then
  echo 'Application not installed yet. Run ./install.sh first.' >&2
  exit 1
fi
mkdir -p "$APPLICATIONS_DIR" "$ICON_DIR"
install -m 644 "$SOURCE_DIR/assets/simple-audio-recorder.svg" "$ICON_DIR/simple-audio-recorder.svg"
cat > "$APPLICATIONS_DIR/simple-audio-recorder.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Version=1.0
Name=Simple Audio Recorder
GenericName=Audio Recorder
Comment=Record microphone and system audio to MP3 or OGG
Exec=$APP_DIR/launch.sh
TryExec=$APP_DIR/launch.sh
Icon=simple-audio-recorder
Terminal=false
Categories=AudioVideo;Audio;Recorder;
Keywords=Audio;Record;Recording;MP3;OGG;Microphone;
StartupNotify=true
DESKTOP
chmod 644 "$APPLICATIONS_DIR/simple-audio-recorder.desktop"
# Retire older menu/icon names only; don't touch recordings or settings.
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
printf 'KDE launcher registered. Search for Simple Audio Recorder in the application menu.\n'
