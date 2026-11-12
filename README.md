# Simple Audio Recorder

Minimal audio recorder for Arch Linux with MP3/OGG export, microphone/system audio capture, live levels, pause/resume, and a KDE tray icon. Uses PySide6 and GStreamer; audio stays local.

## Install (Arch Linux)

```bash
sudo pacman -Syu --needed python python-gobject pyside6 gstreamer gst-plugins-base gst-plugins-good libpulse

git clone https://github.com/sgrue/simple-audio-recorder.git
cd simple-audio-recorder
./install.sh
./install-kde-launcher.sh  # optional KDE launcher registration
```

Run **Simple Audio Recorder** from KDE's launcher or `~/.local/share/simple-audio-recorder/launch.sh`. No pip or Python virtual environment required. The scripts install only to your user account; system packages must be installed separately.

## Uninstall

```bash
./uninstall.sh
```

Recordings and settings are preserved. **X** hides the application to the tray; **Quit** in the tray menu exits.

**Version 1.2.0** · [Repository](https://github.com/sgrue/simple-audio-recorder) · [Issues](https://github.com/sgrue/simple-audio-recorder/issues)
