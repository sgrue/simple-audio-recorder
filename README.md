# Simple Audio Recorder

A lightweight Linux audio recorder for **microphone and system audio**, with MP3/OGG export, live volume bars, pause/resume, and a discreet KDE system-tray icon. Built with Python, PySide6, and GStreamer. Recordings stay local.

## Install

Install the system dependencies for your distribution:

**Arch Linux / EndeavourOS / Manjaro**

```bash
sudo pacman -Syu --needed git python python-pip python-gobject pyside6 \
  gstreamer gst-plugins-base gst-plugins-good gst-plugins-ugly libpulse
```

**Ubuntu / Debian**

```bash
sudo apt install git python3-venv python3-gi gir1.2-gstreamer-1.0 \
  gstreamer1.0-pulseaudio gstreamer1.0-plugins-base \
  gstreamer1.0-plugins-good gstreamer1.0-plugins-ugly pulseaudio-utils
```

Clone and install:

```bash
git clone https://github.com/sgrue/simple-audio-recorder.git
cd simple-audio-recorder
./install.sh
./install-kde-launcher.sh  # optional: adds KDE application-menu entry
```

Run from the application launcher or use `~/.local/share/simple-audio-recorder/launch.sh`.

**Note:** `install.sh` installs app files and ensures PySide6 is available in a local virtual environment. It does not install OS packages. `install-kde-launcher.sh` **only** registers the app icon and desktop entry. Neither requires sudo. The GitHub repository must be accessible to clone it.

## Uninstall

```bash
./uninstall.sh
```

Removes the installed app and KDE launcher. **Recordings and settings are preserved.**

## Use

Choose microphone, system audio, or both; set a filename and format; select **Record**. While recording, the waveform and Pause/Save controls appear. After saving, you can open the folder or delete the last recording. **X hides to tray**; select **Quit** from the tray menu to exit.

## Project

Version **1.1.8** · [GitHub](https://github.com/sgrue/simple-audio-recorder) · [Report an issue](https://github.com/sgrue/simple-audio-recorder/issues) · [Author](https://github.com/sgrue)
