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

The bitrate starts at **96 kbps** on every launch; changes apply only until the application is closed.

Recordings use an automatic temporary filename. After **Save**, the encoder finalizes in the background; the filename dialog appears when the file is complete, while audio-device cleanup can continue separately. A naming dialog then suggests `YYYY-MM-DD_HH-MM-SS_` so you can add a description. Cancel keeps the completed file under its temporary name; if the chosen name exists, you can overwrite it after confirmation, choose another name, or keep the temporary recording.

## Uninstall

```bash
./uninstall.sh
```

Recordings and settings are preserved. **X** hides the application to the tray; **Quit** in the tray menu exits.

**Version 1.2.10** · [Repository](https://github.com/sgrue/simple-audio-recorder) · [Issues](https://github.com/sgrue/simple-audio-recorder/issues)

## License

Simple Audio Recorder is licensed under the GNU General
Public License v3.0 or later (GPL-3.0-or-later).

See [LICENSE](LICENSE) for details.
