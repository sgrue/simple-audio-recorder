#!/usr/bin/env bash
# Uninstall user-local application and KDE integration, preserving recordings/settings.
set -euo pipefail
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
APP_DIR="$DATA_HOME/simple-audio-recorder"
DESKTOP_FILE="$DATA_HOME/applications/simple-audio-recorder.desktop"
ICON_FILE="$DATA_HOME/icons/hicolor/scalable/apps/simple-audio-recorder.svg"

# Avoid removing arbitrary paths if environment variables are misconfigured.
if [[ -z "$DATA_HOME" || "$DATA_HOME" == / || "$APP_DIR" == /simple-audio-recorder ]]; then
  echo 'Unsafe data directory; refusing to uninstall.' >&2
  exit 1
fi

if [[ "${1:-}" != '--yes' ]]; then
  echo 'This will remove Simple Audio Recorder and its KDE launcher.'
  echo 'Recordings and saved settings will not be removed.'
  read -r -p 'Continue? [y/N] ' answer
  [[ "$answer" == [Yy] || "$answer" == [Yy][Ee][Ss] ]] || exit 0
fi

# Only touch files created by the installer. Leave all unknown files untouched.
rm -f -- "$DESKTOP_FILE" "$ICON_FILE"
if [[ -d "$APP_DIR" && ! -L "$APP_DIR" ]]; then
  rm -f -- "$APP_DIR/simple_audio_recorder.py" "$APP_DIR/requirements.txt" "$APP_DIR/launch.sh" "$APP_DIR/.python-interpreter"
  if [[ -d "$APP_DIR/.venv" && ! -L "$APP_DIR/.venv" ]]; then
    rm -rf -- "$APP_DIR/.venv"
  fi
  rmdir -- "$APP_DIR" 2>/dev/null || true
fi

if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$DATA_HOME/applications" >/dev/null 2>&1 || true
fi
if command -v kbuildsycoca6 >/dev/null 2>&1; then
  kbuildsycoca6 >/dev/null 2>&1 || true
elif command -v kbuildsycoca5 >/dev/null 2>&1; then
  kbuildsycoca5 >/dev/null 2>&1 || true
fi
printf 'Simple Audio Recorder uninstalled. Recordings and settings were left untouched.\n'
