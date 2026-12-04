#!/usr/bin/env python3
"""Simple Audio Recorder: a small, local Linux recorder for KDE and other desktops."""

__version__ = "1.2.13"

import datetime as dt
import math
from collections import deque
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from PySide6.QtCore import QEvent, QSettings, Qt, QTimer, QUrl, QThread, Signal

# GStreamer and PySide6 are provided by Arch Linux system packages.
try:
    import gi
    gi.require_version('Gst', '1.0')
    from gi.repository import Gst
    Gst.init(None)
    GST_IMPORT_ERROR = ''
except (ImportError, ValueError) as error:
    Gst = None
    GST_IMPORT_ERROR = str(error)
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPen, QPixmap, QDesktopServices
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFileDialog, QHBoxLayout,
    QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox, QPushButton,
    QSystemTrayIcon, QVBoxLayout, QWidget, QFrame, QScrollArea, QSizePolicy, QDialog, QDialogButtonBox,
)


def _pactl_json(kind):
    """Read the PulseAudio / PipeWire description metadata, not internal node IDs."""
    try:
        proc = subprocess.run(['pactl', '-f', 'json', 'list', kind],
                              capture_output=True, text=True, timeout=5, check=True)
        parsed = json.loads(proc.stdout)
        return parsed if isinstance(parsed, list) else []
    except (OSError, ValueError, subprocess.SubprocessError):
        return []



def default_sink_name():
    """Resolve the output KDE/PipeWire currently uses, not the first monitor."""
    try:
        result = subprocess.run(['pactl', 'get-default-sink'], capture_output=True,
                                text=True, timeout=4, check=True)
        if result.stdout.strip():
            return result.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        result = subprocess.run(['pactl', 'info'], capture_output=True,
                                text=True, timeout=4, check=True)
        for line in result.stdout.splitlines():
            if line.startswith('Default Sink:'):
                return line.split(':', 1)[1].strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return ''


def default_output_monitor(found):
    """Return the monitor tied to the real default output sink."""
    sink = default_sink_name()
    if not sink:
        return ''
    monitors = [name for name, _, is_monitor in found if is_monitor]
    exact = sink + '.monitor'
    if exact in monitors:
        return exact
    # PipeWire implementations may use a monitor name not derived from sink.
    for item in _pactl_json('sources'):
        if item.get('monitor_of_sink_name') == sink and item.get('name') in monitors:
            return item['name']
    return ''


def sources():
    """Return (internal_name, friendly_label, is_monitor) for GStreamer PulseAudio sources."""
    entries = _pactl_json('sources')
    sinks = {item.get('name'): item for item in _pactl_json('sinks')}
    result = []
    if entries:
        for item in entries:
            name = item.get('name') or ''
            if not name:
                continue
            props = item.get('properties') or {}
            monitor = name.endswith('.monitor') or bool(item.get('monitor_of_sink_name'))
            if monitor:
                sink = sinks.get(item.get('monitor_of_sink_name') or name.removesuffix('.monitor'), {})
                sink_props = sink.get('properties') or {}
                desc = (sink.get('description') or sink_props.get('device.description')
                        or item.get('description') or props.get('device.description') or 'System output')
                desc = str(desc).removesuffix(' Monitor').removesuffix(' monitor')
                label = f'Output · {desc}'
            else:
                desc = (item.get('description') or props.get('device.description')
                        or props.get('alsa.card_name') or props.get('node.description'))
                if not desc:
                    desc = 'Microphone' if name == 'default' else name
                label = str(desc)
            result.append((name, label, monitor))
        return result
    # Older pactl versions without JSON support: parse human-readable descriptions.
    try:
        proc = subprocess.run(['pactl', 'list', 'sources'], capture_output=True,
                              text=True, timeout=5, check=True)
        current = {}
        for line in list(proc.stdout.splitlines()) + ['Source #END']:
            stripped = line.strip()
            if stripped.startswith('Source #'):
                if current.get('Name'):
                    name = current['Name']
                    monitor = name.endswith('.monitor')
                    result.append((name, current.get('Description', name), monitor))
                current = {}
            elif stripped.startswith(('Name:', 'Description:')):
                key, value = stripped.split(':', 1)
                current[key] = value.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return result


def icon_for(state):
    """Tray-size legible R mark: subdued idle, soft glow when recording, pause bars."""
    px = QPixmap(96, 96)
    px.fill(Qt.GlobalColor.transparent)
    painter = QPainter(px)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    active = state == 'recording'
    fg = QColor('#eef4ff') if active else QColor('#8b949f')
    if active:
        for diameter, alpha in [(88, 13), (74, 22), (63, 37)]:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(116, 165, 225, alpha))
            painter.drawEllipse((96-diameter)//2, (96-diameter)//2, diameter, diameter)
    painter.setBrush(QColor('#25303d') if active else QColor('#333942'))
    painter.setPen(QPen(QColor('#617b9b') if active else QColor('#646c77'), 2))
    painter.drawEllipse(14, 14, 68, 68)
    font = QFont('Sans Serif', 42, QFont.Weight.DemiBold)
    painter.setFont(font)
    painter.setPen(fg)
    painter.drawText(18, 13, 60, 69, Qt.AlignmentFlag.AlignCenter, 'R')
    if active:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor('#d9eaff'))
        painter.setPen(QPen(QColor('#25303d'), 2))
        # More visible at small Plasma tray sizes, without a red indicator.
        painter.drawEllipse(66, 66, 20, 20)
    elif state == 'paused':
        painter.setPen(QPen(QColor('#b3bcc7'), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawLine(71, 70, 71, 80)
        painter.drawLine(78, 70, 78, 80)
    painter.end()
    return QIcon(px)


STYLE = """
/* Compact, calm dark appearance with one restrained blue accent. */
QMainWindow, QWidget#root, QScrollArea { background: #151a22; color: #e8eef6; }
QLabel { color: #cbd5e2; }
QLabel#heading { font-size: 15px; font-weight: 700; color: #f6f8fc; }
QLabel#subtitle { color: #90a1b5; font-size: 11px; }
QLabel#section { color: #92a8c0; font-size: 10px; font-weight: 700; }
QLabel#timer { color: #f7f9fc; font-size: 27px; font-weight: 700; }
QLabel#state { color: #96a9bd; font-size: 11px; }
QLabel#fieldLabel { font-size: 11px; color: #a9bbcf; }
QFrame#panel { background: #202a36; border: 1px solid #303e4d; border-radius: 11px; }
QComboBox, QLineEdit { background: #151e28; color: #f0f4fa;
  border: 1px solid #3b4c60; border-radius: 8px; padding: 0px 10px;
  selection-background-color: #48698c; }
QComboBox { padding-right: 30px; }
QComboBox::drop-down { subcontrol-origin: padding; subcontrol-position: top right;
  width: 28px; border: none; background: transparent; }
QComboBox:hover, QLineEdit:hover { border-color: #6987a6; }
QComboBox:focus, QLineEdit:focus { border: 1px solid #92b7df; }
QComboBox QAbstractItemView { background: #253241; color: #f5f7fc;
  selection-background-color: #466481; padding: 5px; outline: 0; }
QPushButton { background: #303f52; border: 1px solid #43556b; border-radius: 8px;
  padding: 5px 9px; color: #f0f5fa; font-weight: 600; }
QPushButton:hover { background: #41566d; border-color: #6885a2; }
QPushButton:pressed { background: #26374a; }
QPushButton:disabled { color: #647184; background: #252e39; border-color: #2e3946; }
QPushButton#record { background: #b5d3ee; color: #172434; border-color: #b5d3ee; }
QPushButton#record:hover { background: #d1e6fa; }
QPushButton#record:disabled { background: #354457; color: #8493a5; border-color: #354457; }
QPushButton#flat { background: #263241; border-color: #394a5e; color: #c5d4e3; }
QPushButton#flat:hover { background: #35475c; }
QPushButton#aboutButton { background: transparent; border: 1px solid #3c5066;
  color: #c9dff2; border-radius: 9px; font-size: 20px; font-weight: 700; padding: 0px; }
QPushButton#aboutButton:hover { background: #293a4b; border-color: #7599bd; }
QPushButton#danger { background: #3a2b35; border-color: #664655; color: #fac9d5; }
QPushButton#danger:hover { background: #533440; }
QDialog { background: #19212b; color: #e7f0fa; }
QDialog QLabel { color: #ced9e6; }
QDialog QLabel#aboutTitle { font-size: 18px; font-weight: 700; color: #f6f9ff; }
QDialog QLabel#aboutDetail { color: #a8b8cb; }
QDialog QLabel#aboutLink { color: #a9cef4; }
"""

class LevelHistory(QWidget):
    """10-second bar graph of the actual audio frames sent to the recording output."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.samples = deque([0.0] * 100, maxlen=100)
        self.setFixedHeight(62)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAccessibleName('Recorded audio level over the last ten seconds')
        self.setToolTip('Recorded audio level · previous 10 seconds (RMS)')

    def reset(self):
        self.samples = deque([0.0] * 100, maxlen=100)
        self.update()

    def add_level(self, rms):
        # RMS (not peak) avoids near-full-scale bars from transient peaks.
        # -55 dBFS is nearly invisible; -8 dBFS fills the meter.
        # This is a display-only conversion; recorded gain is unchanged.
        db = 20 * math.log10(max(rms, 1e-9))
        normalized = max(0.0, min(1.0, (db + 55.0) / 47.0))
        self.samples.append(normalized ** 1.25)
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        w, h = self.width(), self.height()
        left, right, top, bottom = 3, 3, 3, 3
        graph_w = max(1, w - left - right)
        graph_h = max(1, h - top - bottom)
        mid = top + graph_h / 2
        p.setPen(QPen(QColor('#303e4d'), 1))
        p.drawLine(left, int(mid), w - right, int(mid))
        n = len(self.samples)
        slot = graph_w / n
        bar_width = max(1, min(5, int(slot - 1)))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor('#91b2d4'))
        for i, level in enumerate(self.samples):
            if level <= 0:
                continue
            bh = max(1, round(level * (graph_h - 2)))
            x = round(left + (i + .5) * slot - bar_width / 2)
            p.drawRect(x, round(mid - bh / 2), bar_width, bh)
        p.end()


class GstCapture:
    """One GStreamer pipeline for capture, mixing, levels and final encoding.

    Level messages are consumed on the Qt timer, avoiding GLib main-loop
    integration and any competing FFmpeg stdout reader.
    """
    def __init__(self, mode, microphone, monitor, destination, audio_format, bitrate):
        if Gst is None:
            raise RuntimeError('GStreamer Python bindings unavailable: ' + GST_IMPORT_ERROR)
        self.pipeline = Gst.Pipeline.new('simple-audio-recorder-capture')
        if self.pipeline is None:
            raise RuntimeError('Could not create GStreamer pipeline')
        self.bus = self.pipeline.get_bus()
        self.error = None
        self.eos = False
        self.levels = []
        self.capture_sources = []
        self._build(mode, microphone, monitor, destination, audio_format, bitrate)

    def make(self, factory, name=None):
        element = Gst.ElementFactory.make(factory, name)
        if element is None:
            raise RuntimeError('Missing GStreamer element: ' + factory +
                               '. Install the GStreamer PulseAudio and codec plugins.')
        self.pipeline.add(element)
        return element

    @staticmethod
    def link(*elements):
        for left, right in zip(elements, elements[1:]):
            if not left.link(right):
                raise RuntimeError(f'Cannot connect {left.get_name()} to {right.get_name()}')

    def _source(self, device, mixer, label):
        source = self.make('pulsesrc', 'capture-' + label)
        source.set_property('device', device)
        source.set_property('do-timestamp', True)
        self.capture_sources.append((label, source))
        queue_element = self.make('queue')
        converter = self.make('audioconvert')
        resampler = self.make('audioresample')
        caps = self.make('capsfilter')
        caps.set_property('caps', Gst.Caps.from_string('audio/x-raw,rate=48000,channels=2'))
        self.link(source, queue_element, converter, resampler, caps)
        # The mixer allocates an independent request sink pad for each source.
        if not caps.link(mixer):
            raise RuntimeError('Could not connect ' + label + ' audio to the mixer')

    def _build(self, mode, microphone, monitor, destination, audio_format, bitrate):
        mixer = self.make('audiomixer', 'mixed-audio')
        mixer.set_property('latency', 20_000_000)  # 20 ms
        if mode in ('mic', 'both'):
            self._source(microphone or 'default', mixer, 'microphone')
        if mode in ('system', 'both'):
            if not monitor:
                raise RuntimeError('No monitor for the selected system output was found')
            self._source(monitor, mixer, 'system')

        converter = self.make('audioconvert')
        resampler = self.make('audioresample')
        meter = self.make('level', 'recording-level')
        meter.set_property('interval', 100_000_000)  # 100 ms / 10 seconds of history
        meter.set_property('post-messages', True)
        final_convert = self.make('audioconvert')
        final_resample = self.make('audioresample')
        if audio_format == 'mp3':
            encoder = self.make('lamemp3enc')
            encoder.set_property('bitrate', int(bitrate))
            encoder.set_property('cbr', True)
            writer = [encoder]
        else:
            encoder = self.make('vorbisenc')
            encoder.set_property('quality', 0.5)
            mux = self.make('oggmux')
            writer = [encoder, mux]
        output = self.make('filesink', 'recorded-file')
        output.set_property('location', str(destination))
        output.set_property('sync', False)
        self.link(mixer, converter, resampler, meter, final_convert, final_resample,
                  *writer, output)

    def start(self):
        result = self.pipeline.set_state(Gst.State.PLAYING)
        if result == Gst.StateChangeReturn.FAILURE:
            self.poll_messages()
            raise RuntimeError(self.error or 'GStreamer could not start the recording')

    def pause(self):
        if self.pipeline.set_state(Gst.State.PAUSED) == Gst.StateChangeReturn.FAILURE:
            raise RuntimeError('GStreamer failed to pause')

    def resume(self):
        if self.pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            raise RuntimeError('GStreamer failed to resume')

    def poll_messages(self):
        self.levels = []
        while True:
            msg = self.bus.pop()
            if msg is None:
                break
            if msg.type == Gst.MessageType.ERROR:
                error, details = msg.parse_error()
                self.error = f'{error.message} ({details or "no details"})'
            elif msg.type == Gst.MessageType.EOS:
                self.eos = True
            elif msg.type == Gst.MessageType.ELEMENT:
                structure = msg.get_structure()
                if structure and structure.get_name() == 'level':
                    levels = structure.get_value('rms')
                    try:
                        loudest_db = max(float(db) for db in levels)
                        self.levels.append(10 ** (max(-120, loudest_db) / 20))
                    except (TypeError, ValueError):
                        pass
        return self.levels

    def finish(self):
        """Ask each live source to finish and wait for EOS at the file sink.

        Sending EOS to the *whole pipeline* can block inside send_event()
        while GStreamer takes streaming locks on live PulseAudio sources.
        GstBaseSrc handles EOS requested on the source element and forwards
        it from its streaming task, allowing audio to drain through the
        mixer and encoder before the pipeline posts its EOS bus message.
        """
        begin = time.monotonic()
        if not self.capture_sources:
            raise RuntimeError('No active capture sources')
        for label, source in self.capture_sources:
            print(f'[Simple Audio Recorder] Requesting EOS from {label} source',
                  file=sys.stderr, flush=True)
            if not source.send_event(Gst.Event.new_eos()):
                raise RuntimeError(f'GStreamer rejected EOS for {label} source')
            print(f'[Simple Audio Recorder] {label} source EOS requested in '
                  f'{time.monotonic() - begin:.2f}s',
                  file=sys.stderr, flush=True)
        sent = time.monotonic()
        deadline = sent + 15.0
        while not self.eos and not self.error and time.monotonic() < deadline:
            self.poll_messages()
            if not self.eos and not self.error:
                time.sleep(0.025)
        if self.error:
            raise RuntimeError(self.error)
        if not self.eos:
            raise RuntimeError('Timed out waiting for the encoder to finalize; '
                               'the partial recording was preserved')
        print(f'[Simple Audio Recorder] EOS request: {sent - begin:.2f}s; '
              f'encoder EOS: {time.monotonic() - sent:.2f}s',
              file=sys.stderr, flush=True)

    def shutdown(self):
        """Release capture devices after encoder finalization (may block)."""
        begin = time.monotonic()
        self.pipeline.set_state(Gst.State.NULL)
        print(f'[Simple Audio Recorder] GStreamer device shutdown: '
              f'{time.monotonic() - begin:.2f}s', file=sys.stderr)

    def abort(self):
        self.pipeline.set_state(Gst.State.NULL)


class FinalizeWorker(QThread):
    """Publish the completed recording as soon as the encoder reaches EOS.

    Keep potentially slow PulseAudio device shutdown outside the UI thread.
    """
    completed = Signal(str)

    def __init__(self, capture, parent=None):
        super().__init__(parent)
        self.capture = capture

    def run(self):
        try:
            # A paused pipeline must be running to process EOS.
            self.capture.resume()
            self.capture.finish()
        except Exception as exc:
            self.completed.emit(str(exc))
        else:
            # EOS on the pipeline bus confirms that the writer has finished.
            # On Linux a finalized file can be renamed while the old filesink
            # descriptor is still open; shutdown continues in this worker.
            self.completed.emit('')
        finally:
            try:
                self.capture.shutdown()
            except Exception as exc:
                print(f'[Simple Audio Recorder] Cleanup warning: {exc}',
                      file=sys.stderr)


class SimpleAudioRecorder(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings('SimpleAudioRecorder', 'SimpleAudioRecorder')
        self.settings.remove('bitrate')
        self.settings.remove('bitrate_default_96_v127')
        # Import existing QuietRec preferences when upgrading from v9.
        if self.settings.value('directory') is None:
            old_settings = QSettings('QuietRec', 'QuietRec')
            for key in ('directory', 'mode', 'format', 'mic_source'):
                value = old_settings.value(key)
                if value is not None:
                    self.settings.setValue(key, value)
        self.state = 'idle'
        self.capture = None
        self.recorded = 0.0
        self.started_at = None
        self.target = None
        self.recording_stamp = None
        self.finalizing = False
        self.finalize_worker = None
        self.cleanup_workers = set()
        self.quit_when_cleanup_done = False
        self.quit_after_save = False
        self.allow_exit = False
        self.received_meter_samples = False
        self.last_level_time = None
        self.last_rms = 0.0

        self.setWindowTitle(f'Simple Audio Recorder {__version__}')
        self.setWindowIcon(icon_for('idle'))
        self.setStyleSheet(STYLE)
        self.resize(366, 395)
        self.setMinimumSize(340, 205)
        # A scroll area keeps every field readable on small laptop screens or
        # when KDE uses large fonts / display scaling.
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setCentralWidget(scroll)
        root = QWidget()
        root.setObjectName('root')
        scroll.setWidget(root)
        self.content_root = root
        layout = QVBoxLayout(root)
        layout.setContentsMargins(10, 3, 10, 6)
        layout.setSpacing(6)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        header_container = QWidget(root)
        header_container.setFixedHeight(32)
        header_container.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        head = QHBoxLayout(header_container)
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(5)
        title = QLabel('Simple Audio Recorder')
        title.setObjectName('heading')
        title.setFixedHeight(26)
        title.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        title.setToolTip(f'Version {__version__}')
        title.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        head.addWidget(title, 1, Qt.AlignmentFlag.AlignVCenter)
        version = QLabel(f'v{__version__}')
        version.setObjectName('subtitle')
        version.setFixedHeight(26)
        head.addWidget(version)
        about_btn = QPushButton('ⓘ')
        about_btn.setObjectName('aboutButton')
        about_btn.setToolTip('About Simple Audio Recorder')
        about_btn.setFixedSize(32, 30)
        about_btn.clicked.connect(self.show_about)
        head.addWidget(about_btn, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(header_container, 0, Qt.AlignmentFlag.AlignTop)

        source_panel = QFrame()
        source_panel.setObjectName('panel')
        src_layout = QVBoxLayout(source_panel)
        src_layout.setContentsMargins(9, 7, 9, 8)
        src_layout.setSpacing(3)
        section = QLabel('SOURCE')
        section.setObjectName('section')
        src_layout.addWidget(section)
        self.mode = QComboBox()
        self.mode.addItem('Microphone', 'mic')
        self.mode.addItem('System audio', 'system')
        self.mode.addItem('Microphone + system audio', 'both')
        src_layout.addWidget(self.mode)
        self.mic_label = QLabel('Microphone device')
        self.mic_label.setObjectName('fieldLabel')
        
        src_layout.addWidget(self.mic_label)
        self.mic = QComboBox()
        src_layout.addWidget(self.mic)
        self.system_note = QLabel('System audio uses the default playback monitor.')
        self.system_note.setObjectName('subtitle')
        self.system_note.setWordWrap(True)
        self.mode.setToolTip('System audio records sound from the default playback monitor; nothing is played by the recorder.')
        refresh = QPushButton('↻')
        refresh.setObjectName('flat')
        self.refresh_button = refresh
        refresh.setToolTip('Refresh microphone devices')
        refresh.clicked.connect(self.refresh_sources)
        mic_row = QHBoxLayout()
        mic_row.setSpacing(5)
        # Move the already-created device selector onto the same row as refresh.
        src_layout.removeWidget(self.mic)
        mic_row.addWidget(self.mic, 1)
        mic_row.addWidget(refresh)
        src_layout.addLayout(mic_row)
        layout.addWidget(source_panel)
        self.source_panel = source_panel

        save_panel = QFrame()
        save_panel.setObjectName('panel')
        savelayout = QVBoxLayout(save_panel)
        savelayout.setContentsMargins(9, 7, 9, 8)
        savelayout.setSpacing(3)
        section = QLabel('SAVE AS')
        section.setObjectName('section')
        savelayout.addWidget(section)
        filename_label = QLabel('Temporary filename')
        filename_label.setObjectName('fieldLabel')
        savelayout.addWidget(filename_label)
        self.temporary_filename = QLabel()
        self.temporary_filename.setObjectName('subtitle')
        self.temporary_filename.setToolTip('Automatically assigned when recording starts. You can rename the completed file after Save.')
        savelayout.addWidget(self.temporary_filename)
        formatrow = QHBoxLayout()
        formatrow.setSpacing(6)
        self.output = QComboBox()
        self.output.addItem('MP3', 'mp3')
        self.output.addItem('Ogg Vorbis', 'ogg')
        formatrow.addWidget(self.output, 1)
        self.bitrate = QComboBox()
        for rate in (96, 128, 160, 192, 256, 320):
            self.bitrate.addItem(f'{rate} kbps', rate)
        formatrow.addWidget(self.bitrate, 1)
        savelayout.addLayout(formatrow)
        folderrow = QHBoxLayout()
        self.folder = QLabel()
        self.folder.setObjectName('subtitle')
        self.folder.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.folder.setWordWrap(False)
        self.folder.setMaximumWidth(200)
        folderrow.addWidget(self.folder, 1)
        folder_btn = QPushButton('Browse…')
        folder_btn.setObjectName('flat')
        folder_btn.clicked.connect(self.pick_folder)
        folderrow.addWidget(folder_btn)
        savelayout.addLayout(folderrow)
        layout.addWidget(save_panel)
        self.save_panel = save_panel

        status_panel = QFrame()
        status_panel.setObjectName('panel')
        status_layout = QVBoxLayout(status_panel)
        status_layout.setContentsMargins(9, 6, 9, 7)
        status_layout.setSpacing(0)
        self.clock = QLabel('00:00:00')
        self.clock.setObjectName('timer')
        self.clock.setAlignment(Qt.AlignmentFlag.AlignCenter)
        status_layout.addWidget(self.clock)
        self.status = QLabel('Ready to record')
        self.status.setObjectName('state')
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status.setWordWrap(False)
        status_layout.addWidget(self.status)
        
        self.level_history = LevelHistory()
        status_layout.addWidget(self.level_history)
        # Kept as a hidden diagnostic label so capture error handling remains
        # unaffected while the visualization consists of bars alone.
        self.signal_status = QLabel('')
        self.signal_status.hide()
        layout.addWidget(status_panel)
        self.status_panel = status_panel

        controls = QHBoxLayout()
        controls.setSpacing(5)
        self.start_btn = QPushButton('●  Record')
        self.start_btn.setObjectName('record')
        self.pause_btn = QPushButton('⏸  Pause')
        self.stop_btn = QPushButton('■  Save')
        # Explicit, identical sizing prevents KDE font/icon metrics from
        # giving the recording controls different heights.
        for button in (self.pause_btn, self.stop_btn):
            button.setFixedHeight(36)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.start_btn.clicked.connect(self.start)
        self.pause_btn.clicked.connect(self.toggle_pause)
        self.stop_btn.clicked.connect(self.stop)
        for btn in (self.start_btn, self.pause_btn, self.stop_btn):
            controls.addWidget(btn, 1)
        layout.addLayout(controls)

        # File actions appear only after a recording has been finalized.
        self.last_saved = None
        self.saved_row = QWidget()
        saved_layout = QVBoxLayout(self.saved_row)
        saved_layout.setContentsMargins(3, 2, 3, 0)
        saved_layout.setSpacing(5)
        self.saved_name = QLabel('Last recording')
        self.saved_name.setObjectName('subtitle')
        self.saved_name.setToolTip('Actions apply only to the last saved recording.')
        saved_layout.addWidget(self.saved_name)
        saved_actions = QHBoxLayout()
        saved_actions.setSpacing(6)
        self.open_folder_btn = QPushButton('Open folder')
        self.open_folder_btn.setObjectName('flat')
        self.open_folder_btn.clicked.connect(self.open_saved_folder)
        saved_actions.addWidget(self.open_folder_btn, 1)
        self.delete_btn = QPushButton('Delete')
        self.delete_btn.setObjectName('danger')
        self.delete_btn.clicked.connect(self.delete_last_recording)
        saved_actions.addWidget(self.delete_btn, 1)
        saved_layout.addLayout(saved_actions)
        layout.addWidget(self.saved_row)
        self.saved_row.hide()
        # Fixed control heights avoid a Qt/KDE style-sheet size-hint mismatch:
        # without this, successive combo-box texts can paint over nearby labels.
        for field in (self.mode, self.mic, self.output, self.bitrate):
            field.setFixedHeight(30)
            field.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        for field in (self.mode, self.mic, self.output, self.bitrate):
            field.setMaxVisibleItems(12)
        self.mode.currentIndexChanged.connect(self.update_controls)
        self.output.currentIndexChanged.connect(self.suggest_filename)

        self.tray_available = QSystemTrayIcon.isSystemTrayAvailable()
        self.tray = None
        if self.tray_available:
            self.tray = QSystemTrayIcon(icon_for('idle'), self)
            self.menu = QMenu()
            self.status_action = QAction('Ready', self.menu)
            self.status_action.setEnabled(False)
            self.menu.addAction(self.status_action)
            self.menu.addSeparator()
            self.show_action = self.menu.addAction('Show window', self.show_window)
            self.record_action = self.menu.addAction('Start recording', self.start)
            self.pause_action = self.menu.addAction('Pause', self.toggle_pause)
            self.stop_action = self.menu.addAction('Stop & save', self.stop)
            self.menu.addSeparator()
            self.menu.addAction('About…', self.show_about)
            self.menu.addAction('Quit', self.quit_app)
            self.tray.setContextMenu(self.menu)
            self.tray.activated.connect(self.tray_activated)
            self.tray.show()

        default_dir = str(Path.home() / 'Music' / 'Recordings')
        self.directory = str(self.settings.value('directory', default_dir))
        self.folder.setText(self.directory)
        self.mode.setCurrentIndex(max(0, self.mode.findData(self.settings.value('mode', 'mic'))))
        self.output.setCurrentIndex(max(0, self.output.findData(self.settings.value('format', 'mp3'))))
        # Always start at 96 kbps. Other selections apply only to this session.
        self.bitrate.setCurrentIndex(self.bitrate.findData(96))
        self.refresh_sources()
        self.suggest_filename()
        self.update_controls()
        self.fit_window_to_content()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(100)
        # KDE/Wayland may not send WindowStateChange to QWidget immediately.
        # Polling the actual minimized state is a small, reliable fallback.
        self.minimize_guard = QTimer(self)
        self.minimize_guard.setInterval(150)
        self.minimize_guard.timeout.connect(self._check_minimize_state)
        self.minimize_guard.start()

    def show_about(self):
        """Readable, automatically sized information dialog with working links."""
        dialog = QDialog(self)
        dialog.setWindowTitle('About Simple Audio Recorder')
        dialog.setStyleSheet(STYLE)
        content = QVBoxLayout(dialog)
        content.setContentsMargins(20, 18, 20, 17)
        content.setSpacing(11)

        heading = QLabel('Simple Audio Recorder')
        heading.setObjectName('aboutTitle')
        content.addWidget(heading)

        version = QLabel(f'Version {__version__}  •  Linux audio recorder')
        version.setObjectName('aboutDetail')
        content.addWidget(version)

        description = QLabel('A lightweight, local recorder for microphone and system audio. '
                             'MP3 and OGG formats, powered by GStreamer.')
        description.setWordWrap(True)
        content.addWidget(description)

        for title, url in (
            ('Project repository', 'https://github.com/sgrue/simple-audio-recorder'),
            ('Report an issue', 'https://github.com/sgrue/simple-audio-recorder/issues'),
        ):
            link = QLabel(f'<a href="{url}" style="color:#a9cef4; text-decoration:none;">{title}</a>')
            link.setObjectName('aboutLink')
            link.setTextFormat(Qt.TextFormat.RichText)
            link.setOpenExternalLinks(True)
            link.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
            link.setWordWrap(True)
            content.addWidget(link)

        close = QPushButton('Close')
        close.setFixedWidth(90)
        close.clicked.connect(dialog.accept)
        content.addWidget(close, 0, Qt.AlignmentFlag.AlignRight)
        # Keep labels wide enough for readable wrapping, independent of the narrow main window.
        screen = self.screen() or QApplication.primaryScreen()
        available_width = screen.availableGeometry().width() if screen else 600
        dialog.resize(min(430, max(280, available_width - 50)), dialog.sizeHint().height())
        dialog.exec()

    def suggest_filename(self):
        """Display a temporary filename; the final name is chosen after Save."""
        timestamp = dt.datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
        self.temporary_filename.setText(f'Recording_{timestamp}.{self.output.currentData()}')

    def refresh_sources(self):
        mic_prev = self.mic.currentData() or self.settings.value('mic_source', '')
        found = sources()
        self.mic.clear()
        self.mic.addItem('Default microphone (system setting)', 'default')
        for name, label, monitor in found:
            if not monitor:
                self.mic.addItem(label, name)
        mic_idx = self.mic.findData(mic_prev)
        if mic_idx >= 0:
            self.mic.setCurrentIndex(mic_idx)
        monitor = default_output_monitor(found)
        if monitor:
            self.system_note.setToolTip('Capture source: ' + monitor)
        else:
            self.system_note.setToolTip('No default system playback monitor detected. Check KDE audio settings.')
        self.update_controls()

    def update_controls(self):
        active = self.state != 'idle'
        # A completed file can be renamed while the old pipeline is still
        # shutting down. Never open a second capture of the same PipeWire /
        # PulseAudio device until that pipeline has fully reached NULL.
        cleaning_up = bool(self.cleanup_workers)
        mode = self.mode.currentData()
        self.mode.setEnabled(not active)
        self.mic_label.setVisible(mode in ('mic', 'both'))
        self.mic.setVisible(mode in ('mic', 'both'))
        self.refresh_button.setVisible(mode in ('mic', 'both'))
        self.system_note.setVisible(False)
        self.mic.setEnabled(not active and mode in ('mic', 'both'))
        self.refresh_button.setEnabled(not active)
        self.output.setEnabled(not active)
        self.bitrate.setEnabled(not active)
        self.delete_btn.setEnabled(not active)
        self.start_btn.setEnabled(not active and not cleaning_up)
        self.start_btn.setToolTip(
            'Releasing audio devices from the previous recording…'
            if cleaning_up else '')
        self.pause_btn.setEnabled(self.state in ('recording', 'paused'))
        self.pause_btn.setText('▶  Resume' if self.state == 'paused' else '⏸  Pause')
        self.stop_btn.setEnabled(self.state in ('recording', 'paused'))
        if self.tray:
            self.record_action.setEnabled(not active and not cleaning_up)
            self.pause_action.setEnabled(self.state in ('recording', 'paused'))
            self.pause_action.setText('Resume' if self.state == 'paused' else 'Pause')
            self.stop_action.setEnabled(self.state in ('recording', 'paused'))
            self.tray.setIcon(icon_for(self.state))
            self.tray.setToolTip('Simple Audio Recorder — ' + {'idle': 'Ready', 'recording': 'Recording', 'paused': 'Paused', 'saving': 'Saving'}.get(self.state, self.state))
        self.setWindowIcon(icon_for(self.state))
        recording_view = self.state in ('recording', 'paused', 'saving')
        self.source_panel.setVisible(not recording_view)
        self.save_panel.setVisible(not recording_view)
        self.status_panel.setVisible(recording_view)
        self.start_btn.setVisible(not recording_view)
        self.pause_btn.setVisible(self.state in ('recording', 'paused'))
        self.stop_btn.setVisible(self.state in ('recording', 'paused'))
        self.saved_row.setVisible(not recording_view and self.last_saved is not None)
        # Switch window sizes with the actual visible content. In particular,
        # the setup view must fit the filename, folder and action row without
        # requiring the user to scroll on an ordinary KDE desktop.
        if not hasattr(self, '_last_recording_view') or self._last_recording_view != recording_view:
            self._last_recording_view = recording_view
            QTimer.singleShot(0, self.fit_window_to_content)
        elif not recording_view:
            # The saved-file actions appear after Stop; allow for that extra row.
            QTimer.singleShot(0, self.fit_window_to_content)

    def fit_window_to_content(self):
        """Size to the visible controls, without a forced empty lower region."""
        self.content_root.layout().activate()
        # QScrollArea's resizable child can expand to fill its old viewport.
        # Use the *layout's intrinsic* size hint instead of the child's current height.
        natural = self.content_root.layout().sizeHint().height()
        preferred = max(225, natural + 12)
        screen = self.screen() or QApplication.primaryScreen()
        if screen:
            preferred = min(preferred, max(225, screen.availableGeometry().height() - 70))
        # A scroll area's old viewport height can temporarily influence Qt's
        # size hints, especially after closing the modal filename dialog.
        # Compute a minimum from the *visible* setup widgets so the last-recording
        # actions are never clipped when returning from the recording view.
        if self.state == 'idle':
            items = [self.content_root.layout().itemAt(i)
                     for i in range(self.content_root.layout().count())]
            visible_heights = []
            for item in items:
                widget = item.widget()
                if widget is not None:
                    if not widget.isHidden():
                        visible_heights.append(widget.sizeHint().height())
                elif item.layout() is not None:
                    # The recording controls occupy one row, whether the
                    # Record button or the Pause/Save buttons are visible.
                    visible_heights.append(max(36, item.layout().sizeHint().height()))
            margins = self.content_root.layout().contentsMargins()
            needed = (sum(visible_heights)
                      + max(0, len(visible_heights) - 1) * self.content_root.layout().spacing()
                      + margins.top() + margins.bottom() + 8)
            if screen:
                needed = min(needed, max(225, screen.availableGeometry().height() - 70))
            preferred = max(preferred, needed)
        # Releasing the dynamic minimum when recording allows the compact view.
        self.setMinimumHeight(205)
        self.resize(self.width(), preferred)

    def pick_folder(self):
        chosen = QFileDialog.getExistingDirectory(self, 'Select recording folder', self.directory)
        if chosen:
            self.directory = chosen
            self.folder.setText(chosen)
            self.settings.setValue('directory', chosen)

    def selected_system_monitor(self):
        # Playback outputs are only consulted to choose their recordable monitor.
        # Simple Audio Recorder never routes audio back to a sound output device.
        return default_output_monitor(sources())

    def launch_capture(self):
        self.capture = GstCapture(
            self.mode.currentData(), self.mic.currentData(),
            self.selected_system_monitor(), self.target,
            self.output.currentData(), self.bitrate.currentData())
        self.capture.start()
        self.started_at = time.monotonic()
        self.signal_status.setText('Connecting to audio source…')
        self.state = 'recording'
        self.update_controls()

    def start(self):
        if self.state != 'idle':
            return
        if self.cleanup_workers:
            # This also guards against a start triggered via keyboard or tray
            # before Qt has refreshed the disabled Start action.
            QMessageBox.information(
                self, 'Finishing previous recording',
                'The previous audio pipeline is still releasing its devices. '
                'Please start the next recording once cleanup has finished.')
            return
        if Gst is None:
            QMessageBox.warning(self, 'GStreamer unavailable',
                'Install python3-gi, gir1.2-gstreamer-1.0 and the GStreamer plugins.\n\n'
                + GST_IMPORT_ERROR)
            return
        if self.mode.currentData() in ('system', 'both') and not self.selected_system_monitor():
            QMessageBox.warning(self, 'No system audio source',
                'No monitor was found for the current default playback device. Check KDE audio routing and refresh devices.')
            return
        try:
            Path(self.directory).mkdir(parents=True, exist_ok=True)
            self.recorded = 0.0
            self.recording_stamp = dt.datetime.now().strftime("%Y-%m-%d_%H-%M-%S_")
            self.level_history.reset()
            self.received_meter_samples = False
            self.last_level_time = None
            self.last_rms = 0.0
            extension = self.output.currentData()
            stem = 'Recording_' + self.recording_stamp.rstrip('_')
            self.target = Path(self.directory) / f'{stem}.{extension}'
            seq = 2
            while self.target.exists():
                self.target = Path(self.directory) / f'{stem}_{seq}.{extension}'
                seq += 1
            self.temporary_filename.setText(self.target.name)
            for key, value in [('mode', self.mode.currentData()), ('format', extension),
                               ('mic_source', self.mic.currentData()),
                               ('system_source', '__default_output__')]:
                self.settings.setValue(key, value)
            self.launch_capture()
        except Exception as exc:
            self.cleanup()
            self.state = 'idle'
            self.update_controls()
            QMessageBox.critical(self, 'Could not start', str(exc))

    def toggle_pause(self):
        if not self.capture:
            return
        try:
            if self.state == 'recording':
                self.capture.pause()
                self.recorded += time.monotonic() - self.started_at
                self.started_at = None
                self.state = 'paused'
            elif self.state == 'paused':
                self.capture.resume()
                self.started_at = time.monotonic()
                self.state = 'recording'
            self.update_controls()
        except Exception as exc:
            QMessageBox.critical(self, 'Could not change recording state', str(exc))

    def stop(self):
        if self.state not in ('recording', 'paused'):
            return
        self.finalizing = True
        self.state = 'saving'
        if self.started_at is not None:
            self.recorded += time.monotonic() - self.started_at
            self.started_at = None
        self.saving_started_at = time.monotonic()
        self.status.setText('Saving recording…')
        self.signal_status.setText('Finalizing audio file. Do not exit.')
        self.update_controls()
        # Do not call GStreamer finalize or set_state(NULL) on the GUI thread.
        self.finalize_worker = FinalizeWorker(self.capture, self)
        self.finalize_worker.completed.connect(self._finalized)
        self.finalize_worker.finished.connect(self._cleanup_finished)
        self.cleanup_workers.add(self.finalize_worker)
        self.finalize_worker.start()

    def choose_saved_name(self, recording):
        """Offer a final name after finalization. Cancellation preserves the audio file."""
        recording = recording.resolve()
        suggestion = self.recording_stamp or dt.datetime.now().strftime('%Y-%m-%d_%H-%M-%S_')
        if not self.isVisible():
            self.showNormal()
            self.raise_()
            self.activateWindow()
        while True:
            dialog = QDialog(self)
            dialog.setWindowTitle('Name recording')
            dialog.setStyleSheet(STYLE)
            form = QVBoxLayout(dialog)
            form.setContentsMargins(15, 14, 15, 14)
            form.setSpacing(9)
            form.addWidget(QLabel('Filename (without extension):'))
            editor = QLineEdit(suggestion, dialog)
            editor.setFixedHeight(34)
            editor.setToolTip('Add a description after the timestamp, or edit the whole filename.')
            form.addWidget(editor)
            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                       QDialogButtonBox.StandardButton.Cancel)
            buttons.button(QDialogButtonBox.StandardButton.Ok).setText('Save filename')
            buttons.button(QDialogButtonBox.StandardButton.Cancel).setText('Keep original name')
            buttons.accepted.connect(dialog.accept)
            buttons.rejected.connect(dialog.reject)
            form.addWidget(buttons)
            dialog.setMinimumWidth(390)
            editor.setFocus()
            editor.setCursorPosition(len(suggestion))
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return recording
            stem = editor.text().strip()
            suffix = recording.suffix
            if stem.lower().endswith(suffix.lower()):
                stem = stem[:-len(suffix)].strip()
            if not stem or stem in ('.', '..') or '/' in stem or '\\' in stem or '\x00' in stem:
                QMessageBox.warning(self, 'Invalid filename',
                                    'Choose a name without slashes or directory components.')
                suggestion = stem or suggestion
                continue
            chosen = recording.with_name(stem + suffix)
            if chosen == recording:
                return recording
            overwrite = False
            if chosen.exists():
                prompt = QMessageBox(self)
                prompt.setIcon(QMessageBox.Icon.Warning)
                prompt.setWindowTitle('Recording already exists')
                prompt.setText(f'A recording named "{chosen.name}" already exists.')
                prompt.setInformativeText(
                    'Overwriting will permanently replace the existing recording. '
                    'The recording you just made is safe until you confirm.')
                replace_button = prompt.addButton('Overwrite', QMessageBox.ButtonRole.DestructiveRole)
                another_button = prompt.addButton('Choose another name', QMessageBox.ButtonRole.AcceptRole)
                keep_button = prompt.addButton('Keep original', QMessageBox.ButtonRole.RejectRole)
                prompt.setDefaultButton(another_button)
                prompt.setEscapeButton(keep_button)
                prompt.exec()
                if prompt.clickedButton() is keep_button:
                    return recording
                if prompt.clickedButton() is not replace_button:
                    suggestion = stem
                    continue
                overwrite = True
            try:
                # os.replace atomically replaces an existing destination on the
                # same filesystem. The freshly recorded file stays intact if
                # this operation fails. Never overwrite without confirmation.
                if overwrite:
                    os.replace(recording, chosen)
                else:
                    recording.rename(chosen)
            except OSError as exc:
                QMessageBox.warning(self, 'Could not rename recording',
                                    f'{exc}\n\nThe recording remains saved as {recording.name}.')
                return recording
            return chosen

    def _finalized(self, failure):
        # EOS has reached the filesink: the encoded file is now finalized.
        # Do not wait for pipeline.set_state(NULL) here: on some PulseAudio
        # setups releasing capture devices takes minutes. The worker finishes
        # that shutdown separately, and is retained until QThread.finished.
        self.finalize_worker = None
        self.capture = None
        self.quit_after_save = self.quit_after_save and not bool(failure)
        try:
            if failure:
                raise RuntimeError(failure)
            if not self.target.exists() or self.target.stat().st_size < 128:
                raise RuntimeError('No usable recording was saved. Check the audio source.')
        except Exception as exc:
            self.quit_after_save = False
            self.status.setText('Could not finalize recording')
            QMessageBox.critical(self, 'Could not save recording',
                f'{exc}\n\nDo not delete the partial recording. File: {self.target}')
        else:
            self.clock.setText('00:00:00')
            # A completed file is safe even if the optional naming UI misbehaves.
            self.last_saved = self.target.resolve()
            self.saved_name.setText('Last recording')
            self.saved_row.show()
            self.status.setText('Recording saved')
            try:
                self.last_saved = self.choose_saved_name(self.last_saved)
            except Exception as exc:
                QMessageBox.warning(self, 'Recording saved',
                                    f'Your audio is saved at:\n{self.last_saved}\n\n'
                                    f'It could not be renamed: {exc}')
            self.target = self.last_saved
            self.saved_name.setToolTip(f'Last saved recording: {self.last_saved.name}')
            self.suggest_filename()
            self.signal_status.setText('Recording saved')
        finally:
            self.state = 'idle'
            self.finalizing = False
            self.update_controls()
            # The modal filename dialog has only just closed. KDE/Qt may not
            # have applied the new panel geometry by the first queued resize;
            # repeat once after the event loop settles, without a modal window.
            QTimer.singleShot(100, self.fit_window_to_content)
        if self.quit_after_save:
            self.quit_after_save = False
            self.quit_when_cleanup_done = True
            if not self.cleanup_workers:
                QTimer.singleShot(0, self.quit_app)

    def _cleanup_finished(self):
        worker = self.sender()
        if worker in self.cleanup_workers:
            self.cleanup_workers.remove(worker)
            worker.deleteLater()
        if not self.cleanup_workers and self.state == 'idle':
            self.update_controls()
            self.status.setText('Ready')
        if self.quit_when_cleanup_done and not self.cleanup_workers:
            self.quit_when_cleanup_done = False
            QTimer.singleShot(0, self.quit_app)

    def open_saved_folder(self):
        if self.last_saved is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.last_saved.parent)))

    def delete_last_recording(self):
        if self.state != 'idle' or self.last_saved is None:
            return
        target = self.last_saved
        if not target.is_file():
            self.last_saved = None
            self.saved_row.hide()
            self.status.setText('Recording file no longer exists')
            return
        decision = QMessageBox.question(
            self, 'Delete recording?',
            f'Delete the saved recording "{target.name}"?\n\nThis cannot be undone.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel)
        if decision != QMessageBox.StandardButton.Yes:
            return
        try:
            target.unlink()
        except OSError as exc:
            QMessageBox.warning(self, 'Could not delete recording', str(exc))
            return
        self.last_saved = None
        self.saved_row.hide()
        self.status.setText('Recording deleted')
        self.signal_status.setText('Ready to record')

    def cleanup(self):
        if self.capture:
            self.capture.abort()
            self.capture = None

    def drain_meter_queue(self):
        if self.state == 'saving':
            return  # The worker exclusively drains GStreamer's bus during EOS.
        if not self.capture:
            return
        levels = self.capture.poll_messages()
        if levels:
            self.received_meter_samples = True
            self.last_level_time = time.monotonic()
            self.last_rms = levels[-1]
            for level in levels:
                self.level_history.add_level(level)

    def tick(self):
        self.drain_meter_queue()
        if self.state == 'saving':
            elapsed = int(time.monotonic() - self.saving_started_at)
            self.status.setText(f'Saving recording… {elapsed}s')
        if self.state == 'recording':
            if not self.received_meter_samples:
                if self.started_at and time.monotonic() - self.started_at > 3:
                    self.signal_status.setText('No meter samples yet — check input / audio routing')
            elif self.last_level_time and time.monotonic() - self.last_level_time > 3:
                self.signal_status.setText('Audio stream stalled — check selected device')
            elif self.last_rms < 0.0003:
                self.signal_status.setText('Signal: silence / very low level')
            else:
                level_db = 20 * math.log10(max(self.last_rms, 1e-9))
                self.signal_status.setText(f'Signal detected · {level_db:.0f} dBFS')
        if self.state == 'recording' and self.capture and self.capture.error:
            error_text = self.capture.error
            self.capture.abort()
            self.capture = None
            self.started_at = None
            self.state = 'idle'
            self.update_controls()
            self.status.setText('Audio capture failed')
            self.signal_status.setText('Audio input stopped unexpectedly')
            QMessageBox.critical(self, 'Audio capture failed',
                f'{error_text}\n\nA partial audio file may exist at: {self.target}')
            return
        if self.state in ('recording', 'paused'):
            elapsed = self.recorded
            if self.state == 'recording' and self.started_at is not None:
                elapsed += time.monotonic() - self.started_at
            secs = int(elapsed)
            stamp = f'{secs // 3600:02}:{(secs // 60) % 60:02}:{secs % 60:02}'
            name = 'Recording' if self.state == 'recording' else 'Paused'
            self.clock.setText(stamp)
            self.status.setText(name)
            if self.tray:
                self.status_action.setText(f'{name} · {stamp}')
                self.tray.setToolTip(f'Simple Audio Recorder — {name} · {stamp}')
        elif self.tray:
            self.status_action.setText(
                'Finishing previous recording…' if self.cleanup_workers else 'Ready')

    def tray_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            if self.isVisible():
                self.minimize_to_tray()
            else:
                self.show_window()

    def _check_minimize_state(self):
        """Catch native KDE titlebar minimization even if Qt misses its event."""
        if self.allow_exit or not self.isVisible():
            return
        if self.isMinimized() or bool(self.windowState() & Qt.WindowState.WindowMinimized):
            if self.tray and self.tray.isVisible():
                self.minimize_to_tray()

    def minimize_to_tray(self):
        """Hide the window entirely; a hidden window has no taskbar entry."""
        if self.tray and self.tray.isVisible():
            self.hide()
            # Clear the minimized bit while hidden to ensure tray restoration
            # works with KWin on both X11 and Wayland.
            self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        else:
            # Never strand the user in a hidden window without a working tray.
            self.showMinimized()

    def show_window(self):
        self.setWindowState(self.windowState() & ~Qt.WindowState.WindowMinimized)
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def changeEvent(self, event):
        super().changeEvent(event)
        if (event.type() == QEvent.Type.WindowStateChange
                and not self.allow_exit
                and self.isMinimized()
                and self.tray and self.tray.isVisible()):
            # Defer until KDE has finished applying the titlebar action.
            QTimer.singleShot(0, self.minimize_to_tray)

    def closeEvent(self, event):
        """Titlebar X hides to tray; only the tray Quit command terminates."""
        if not self.allow_exit and self.tray and self.tray.isVisible():
            event.ignore()
            self.minimize_to_tray()
            return
        # If the tray is unavailable, never leave an invisible, uncloseable app.
        if not self.allow_exit:
            if not self._confirm_quit():
                event.ignore()
                return
        self.allow_exit = True
        if self.tray:
            self.tray.hide()
        event.accept()
        QApplication.instance().quit()

    def _confirm_quit(self):
        """Stop and finalize a running recording before exiting on explicit Quit."""
        if self.finalizing or self.state == 'saving':
            QMessageBox.information(self, 'Saving recording',
                                    'The recording is still being saved. Please try again after it finishes.')
            return False
        if self.cleanup_workers:
            # Keep QThread objects alive while PulseAudio/GStreamer releases
            # its capture devices. The file is already finalized at EOS.
            self.quit_when_cleanup_done = True
            QMessageBox.information(self, 'Recording saved',
                'The recording has been saved. Audio-device cleanup is still running; '
                'the application will quit automatically once it finishes.')
            return False
        if self.state in ('recording', 'paused'):
            choice = QMessageBox.question(
                self, 'Stop recording and quit?',
                'Stop and save the current recording before exiting?',
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel)
            if choice != QMessageBox.StandardButton.Yes:
                return False
            self.quit_after_save = True
            self.stop()
            return False  # Quit once finalization has completed successfully.
        return True

    def quit_app(self):
        """The tray menu is the explicit way to exit the application."""
        if not self._confirm_quit():
            return
        self.allow_exit = True
        self.close()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName('Simple Audio Recorder')
    app.setApplicationVersion(__version__)
    app.setQuitOnLastWindowClosed(False)
    window = SimpleAudioRecorder()
    window.show()
    app.aboutToQuit.connect(lambda: window.cleanup() if window.state == 'idle' else None)
    return app.exec()


if __name__ == '__main__':
    sys.exit(main())
