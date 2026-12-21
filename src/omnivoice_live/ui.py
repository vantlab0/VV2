from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
import webbrowser
from pathlib import Path

import numpy as np
import sounddevice as sd
import soundfile as sf
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QProgressDialog,
    QPushButton,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .audio_io import list_devices, resolve_device
from .config import AppConfig
from .conversion import ConversionPipeline, RvcConverter, SeedVcConverter
from .pipeline import LivePipeline
from .recorder import MicRecorder
from .theme import STYLESHEET, primary_button
from .tts import GenerateWorker, get_service
from .updater import (
    UpdateInfo,
    check_for_update,
    current_build,
    download_update,
    launch_update,
)
from .vbcable import VB_CABLE_PAGE, install_vbcable
from .voices import VoiceProfile, VoiceStore
from . import __version__

ASR_MODELS = ["base.en", "small.en", "medium.en"]
LANGUAGES = [("English", "en"), ("Auto-detect", None)]
DEFAULT_LABEL = "System default"
NONE_LABEL = "None"
MODEL_RATE = 24000


class RecordDialog(QDialog):
    """Modal recorder: live level meter, timer, then a WAV path."""

    level_changed = Signal(float)
    elapsed_changed = Signal(float)

    def __init__(self, device=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Record voice sample")
        self.setModal(True)
        self.setMinimumWidth(460)
        self.setStyleSheet(STYLESHEET)
        self.wav_path: str | None = None
        self._started_at: float | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        title = QLabel("Record a voice sample")
        title.setObjectName("dialogTitle")
        hint = QLabel(
            "Speak naturally for 5–15 seconds. A quiet room and a good "
            "microphone give the best clone."
        )
        hint.setWordWrap(True)
        hint.setObjectName("hint")

        self.timer_label = QLabel("00:00")
        self.timer_label.setObjectName("recordTimer")
        self.timer_label.setAlignment(Qt.AlignCenter)

        self.level = QProgressBar()
        self.level.setRange(0, 100)
        self.level.setTextVisible(False)

        buttons = QHBoxLayout()
        self.cancel_btn = QPushButton("Cancel")
        self.use_btn = primary_button("Stop & use")
        buttons.addStretch(1)
        buttons.addWidget(self.cancel_btn)
        buttons.addWidget(self.use_btn)

        layout.addWidget(title)
        layout.addWidget(hint)
        layout.addWidget(self.timer_label)
        layout.addWidget(self.level)
        layout.addLayout(buttons)

        self.recorder = MicRecorder(device=device, on_level=self.level_changed.emit)
        self.level_changed.connect(lambda value: self.level.setValue(int(value * 100)))
        self.elapsed_changed.connect(self._render_elapsed)

        self._clock = QTimer(self)
        self._clock.timeout.connect(self._tick)
        self.use_btn.clicked.connect(self._finish)
        self.cancel_btn.clicked.connect(self.reject)

    def showEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().showEvent(event)
        if self._started_at is not None:
            return
        try:
            self.recorder.start()
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Microphone", str(exc))
            QTimer.singleShot(0, self.reject)
            return
        self._started_at = time.monotonic()
        self._clock.start(100)

    def _tick(self) -> None:
        if self._started_at is not None:
            self.elapsed_changed.emit(time.monotonic() - self._started_at)

    def _render_elapsed(self, seconds: float) -> None:
        self.timer_label.setText(f"{int(seconds) // 60:02d}:{int(seconds) % 60:02d}")

    def _finish(self) -> None:
        audio, rate = self.recorder.stop()
        duration = audio.size / rate if rate else 0.0
        if duration < 3:
            QMessageBox.warning(self, "Too short", "Record at least 3 seconds.")
            try:
                self.recorder.start()
                self._started_at = time.monotonic()
            except Exception:  # noqa: BLE001
                pass
            return

        path = Path(tempfile.gettempdir()) / f"omnivoice_rec_{int(time.time())}.wav"
        sf.write(path, audio, rate)
        self.wav_path = str(path)
        self._clock.stop()
        self.accept()

    def reject(self) -> None:
        self._clock.stop()
        try:
            self.recorder.stop()
        except Exception:  # noqa: BLE001
            pass
        super().reject()


class MainWindow(QMainWindow):
    # Worker threads emit these; Qt delivers them on the UI thread.
    transcript_ready = Signal(str)
    status_changed = Signal(str)
    latency_ready = Signal(float)
    live_status_changed = Signal(str)
    voice_encoded = Signal(str)
    encode_failed = Signal(str)
    generation_done = Signal(object)
    generation_failed = Signal(str)
    conversion_started = Signal()
    conversion_failed = Signal(str)
    vbcable_status = Signal(str)
    vbcable_done = Signal()
    vbcable_failed = Signal(str)
    update_checked = Signal(object, bool)
    update_failed = Signal(str)
    update_progress = Signal(int, int)
    update_ready = Signal(str)

    def __init__(self, config: AppConfig, voices: VoiceStore):
        super().__init__()
        self.config = config
        self.voices = voices
        self.service = get_service()
        self.pipeline: LivePipeline | ConversionPipeline | None = None
        self._pending_pipeline = None
        self.last_audio: np.ndarray | None = None
        self._busy = False
        self._loading_settings = False
        self._update_busy = False
        self._update_progress: QProgressDialog | None = None

        self.setWindowTitle("vv2")
        self.resize(940, 760)
        self.setStyleSheet(STYLESHEET)
        self._autoconfigure_devices()
        self._build_ui()
        self._connect_signals()
        self._load_settings()
        self._refresh_voice_list()
        self._refresh_enabled()
        self._refresh_cable_banner()

    # -- construction ------------------------------------------------------
    def _build_ui(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(16)

        header = QHBoxLayout()
        title_col = QVBoxLayout()
        title = QLabel("vv2")
        title.setObjectName("title")
        subtitle = QLabel("Voice cloning studio & live call microphone")
        subtitle.setObjectName("subtitle")
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        header.addLayout(title_col)
        header.addStretch(1)
        self.update_btn = QPushButton("Check for updates")
        header.addWidget(self.update_btn)
        header.addSpacing(8)
        self.status_pill = QLabel("Ready")
        self.status_pill.setObjectName("statusPill")
        header.addWidget(self.status_pill)
        root.addLayout(header)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_studio_tab(), "Voice Studio")
        self.tabs.addTab(self._build_live_tab(), "Live Call")
        self.tabs.addTab(self._build_settings_tab(), "Settings")
        root.addWidget(self.tabs, 1)

    def _build_studio_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(14)

        voices_box = QGroupBox("Your voices")
        voices_layout = QVBoxLayout(voices_box)
        self.voice_list = QListWidget()
        self.voice_list.setMinimumHeight(110)
        voices_layout.addWidget(self.voice_list)

        voice_buttons = QHBoxLayout()
        self.upload_btn = QPushButton("Upload audio…")
        self.record_btn = primary_button("Record voice")
        self.delete_voice_btn = QPushButton("Delete")
        voice_buttons.addWidget(self.upload_btn)
        voice_buttons.addWidget(self.record_btn)
        voice_buttons.addStretch(1)
        voice_buttons.addWidget(self.delete_voice_btn)
        voices_layout.addLayout(voice_buttons)
        layout.addWidget(voices_box)

        quality_box = QGroupBox("Cloning quality")
        quality_form = QFormLayout(quality_box)
        speed_row = QHBoxLayout()
        self.speed_slider = QSlider(Qt.Horizontal)
        self.speed_slider.setRange(50, 200)
        self.speed_slider.setValue(100)
        self.speed_value = QLabel("1.00×")
        speed_row.addWidget(self.speed_slider, 1)
        speed_row.addWidget(self.speed_value)
        quality_form.addRow("Speed:", speed_row)

        self.steps_spin = QSpinBox()
        self.steps_spin.setRange(4, 32)
        self.steps_spin.setValue(16)
        self.steps_spin.setToolTip(
            "Diffusion steps. More steps = better quality but slower, "
            "especially on CPU. 8–16 is a good live-call range."
        )
        quality_form.addRow("Diffusion steps:", self.steps_spin)

        quality_hint = QLabel(
            "For the best clone use 5–15 s of clean speech (no music), in the "
            "same language as the output, and give the reference transcript "
            "when you add the voice."
        )
        quality_hint.setObjectName("hint")
        quality_hint.setWordWrap(True)
        quality_form.addRow(quality_hint)
        layout.addWidget(quality_box)

        input_frame = QFrame()
        input_frame.setObjectName("inputBar")
        input_layout = QVBoxLayout(input_frame)
        input_layout.setContentsMargins(12, 10, 12, 10)
        input_layout.setSpacing(8)
        self.input_text = QTextEdit()
        self.input_text.setObjectName("inputText")
        self.input_text.setPlaceholderText("Type what you want the cloned voice to say…")
        self.input_text.setFixedHeight(110)
        speak_row = QHBoxLayout()
        speak_row.addStretch(1)
        self.speak_btn = primary_button("Speak  ▶")
        self.speak_btn.setMinimumWidth(130)
        speak_row.addWidget(self.speak_btn)
        input_layout.addWidget(self.input_text)
        input_layout.addLayout(speak_row)
        layout.addWidget(input_frame)

        output_row = QHBoxLayout()
        self.play_btn = QPushButton("Play last")
        self.save_btn = QPushButton("Save WAV…")
        self.play_btn.setEnabled(False)
        self.save_btn.setEnabled(False)
        output_row.addWidget(self.play_btn)
        output_row.addWidget(self.save_btn)
        output_row.addStretch(1)
        layout.addLayout(output_row)
        layout.addStretch(1)
        return page

    def _build_live_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(14)

        engine_box = QGroupBox("Voice engine")
        engine_layout = QVBoxLayout(engine_box)
        engine_row = QHBoxLayout()
        engine_row.addWidget(QLabel("Mode:"))
        self.engine_combo = QComboBox()
        self.engine_combo.addItem("Speech clone (OmniVoice TTS)", "omnivoice")
        self.engine_combo.addItem("Voice changer: Seed-VC (zero-shot)", "seedvc")
        self.engine_combo.addItem("Voice changer: RVC (trained model)", "rvc")
        engine_row.addWidget(self.engine_combo, 1)
        engine_layout.addLayout(engine_row)

        self.engine_stack = QStackedWidget()
        engine_layout.addWidget(self.engine_stack)

        page_omni = QWidget()
        omni_layout = QVBoxLayout(page_omni)
        omni_layout.setContentsMargins(0, 0, 0, 0)
        omni_hint = QLabel(
            "Speaks in the voice selected in Voice Studio. Your speech is "
            "transcribed and then re-spoken by OmniVoice."
        )
        omni_hint.setObjectName("hint")
        omni_hint.setWordWrap(True)
        omni_layout.addWidget(omni_hint)
        self.engine_stack.addWidget(page_omni)

        page_seed = QWidget()
        seed_form = QFormLayout(page_seed)
        seed_form.setContentsMargins(0, 0, 0, 0)
        self.seed_voice_combo = QComboBox()
        seed_form.addRow("Reference voice:", self.seed_voice_combo)
        seed_repo_row = QHBoxLayout()
        self.seed_repo_edit = QLineEdit()
        self.seed_repo_edit.setPlaceholderText("Path to your seed-vc clone")
        self.seed_repo_btn = QPushButton("Browse…")
        seed_repo_row.addWidget(self.seed_repo_edit, 1)
        seed_repo_row.addWidget(self.seed_repo_btn)
        seed_form.addRow("Seed-VC folder:", seed_repo_row)
        self.vc_steps_spin = QSpinBox()
        self.vc_steps_spin.setRange(4, 50)
        seed_form.addRow("Diffusion steps:", self.vc_steps_spin)
        self.vc_pitch_spin = QSpinBox()
        self.vc_pitch_spin.setRange(-24, 24)
        self.vc_pitch_spin.setSuffix(" st")
        seed_form.addRow("Pitch shift:", self.vc_pitch_spin)
        self.engine_stack.addWidget(page_seed)

        page_rvc = QWidget()
        rvc_form = QFormLayout(page_rvc)
        rvc_form.setContentsMargins(0, 0, 0, 0)
        rvc_model_row = QHBoxLayout()
        self.rvc_model_edit = QLineEdit()
        self.rvc_model_edit.setPlaceholderText("model.pth")
        self.rvc_model_btn = QPushButton("Browse…")
        rvc_model_row.addWidget(self.rvc_model_edit, 1)
        rvc_model_row.addWidget(self.rvc_model_btn)
        rvc_form.addRow("RVC model:", rvc_model_row)
        rvc_index_row = QHBoxLayout()
        self.rvc_index_edit = QLineEdit()
        self.rvc_index_edit.setPlaceholderText("added_IVF…index (optional)")
        self.rvc_index_btn = QPushButton("Browse…")
        rvc_index_row.addWidget(self.rvc_index_edit, 1)
        rvc_index_row.addWidget(self.rvc_index_btn)
        rvc_form.addRow("Index file:", rvc_index_row)
        self.rvc_f0_combo = QComboBox()
        self.rvc_f0_combo.addItems(["rmvpe", "harvest", "crepe", "pm"])
        rvc_form.addRow("Pitch method:", self.rvc_f0_combo)
        self.rvc_pitch_spin = QSpinBox()
        self.rvc_pitch_spin.setRange(-24, 24)
        self.rvc_pitch_spin.setSuffix(" st")
        rvc_form.addRow("Pitch shift:", self.rvc_pitch_spin)
        self.rvc_index_spin = QSpinBox()
        self.rvc_index_spin.setRange(0, 100)
        self.rvc_index_spin.setSuffix(" %")
        rvc_form.addRow("Index rate:", self.rvc_index_spin)
        self.engine_stack.addWidget(page_rvc)

        layout.addWidget(engine_box)

        cable_banner = QFrame()
        cable_banner.setObjectName("cableBanner")
        cable_layout = QHBoxLayout(cable_banner)
        cable_layout.setContentsMargins(12, 10, 12, 10)
        self.cable_label = QLabel(
            "Virtual microphone not detected. For calls, install the free VB-Cable "
            "and choose “CABLE Output” as the microphone in WhatsApp."
        )
        self.cable_label.setWordWrap(True)
        self.cable_btn = QPushButton("Install VB-Cable")
        cable_layout.addWidget(self.cable_label, 1)
        cable_layout.addWidget(self.cable_btn)
        self.cable_banner = cable_banner
        layout.addWidget(cable_banner)

        devices_box = QGroupBox("Audio routing")
        devices_form = QFormLayout(devices_box)
        self.input_combo = QComboBox()
        self.output_combo = QComboBox()
        self.monitor_combo = QComboBox()
        self._fill_devices(self.input_combo, "input", self.config.input_device)
        self._fill_devices(self.output_combo, "output", self.config.output_device)
        self._fill_devices(
            self.monitor_combo,
            "output",
            self.config.monitor_device,
            none_label=True,
            default_label=False,
        )
        devices_form.addRow("Microphone:", self.input_combo)
        devices_form.addRow("To call (virtual mic):", self.output_combo)
        devices_form.addRow("Monitor (headphones):", self.monitor_combo)
        layout.addWidget(devices_box)

        live_box = QGroupBox("Live call")
        live_layout = QVBoxLayout(live_box)
        live_row = QHBoxLayout()
        self.live_btn = primary_button("Go Live")
        self.live_btn.setCheckable(True)
        self.live_btn.setMinimumHeight(44)
        self.live_status = QLabel("Idle")
        self.latency_label = QLabel("Latency: –")
        live_row.addWidget(self.live_btn)
        live_row.addWidget(self.live_status)
        live_row.addStretch(1)
        live_row.addWidget(self.latency_label)
        live_layout.addLayout(live_row)

        hint = QLabel(
            "Set the virtual cable as the output here, then choose "
            "“CABLE Output” as the microphone in WhatsApp (or as the Windows "
            "default recording device). Use headphones to avoid echo."
        )
        hint.setObjectName("hint")
        hint.setWordWrap(True)
        live_layout.addWidget(hint)

        self.transcript = QTextEdit()
        self.transcript.setReadOnly(True)
        self.transcript.setPlaceholderText("Recognized speech appears here…")
        live_layout.addWidget(self.transcript)
        layout.addWidget(live_box, 1)
        return page

    def _build_settings_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(14)

        asr_box = QGroupBox("Speech recognition")
        asr_form = QFormLayout(asr_box)
        self.asr_combo = QComboBox()
        self.asr_combo.addItems(ASR_MODELS)
        self.language_combo = QComboBox()
        for label, code in LANGUAGES:
            self.language_combo.addItem(label, code)
        asr_form.addRow("Whisper model:", self.asr_combo)
        asr_form.addRow("Language:", self.language_combo)
        layout.addWidget(asr_box)

        vad_box = QGroupBox("Microphone detection (VAD)")
        vad_form = QFormLayout(vad_box)
        self.vad_spin = QSpinBox()
        self.vad_spin.setRange(0, 3)
        self.silence_spin = QSpinBox()
        self.silence_spin.setRange(200, 1200)
        self.silence_spin.setSingleStep(50)
        self.silence_spin.setSuffix(" ms")
        self.max_utt_spin = QSpinBox()
        self.max_utt_spin.setRange(5, 30)
        self.max_utt_spin.setSuffix(" s")
        self.mute_check = QCheckBox("Mute mic while the cloned voice is speaking")
        vad_form.addRow("Sensitivity (0–3):", self.vad_spin)
        vad_form.addRow("End of sentence silence:", self.silence_spin)
        vad_form.addRow("Max utterance:", self.max_utt_spin)
        vad_form.addRow("", self.mute_check)
        layout.addWidget(vad_box)

        tts_box = QGroupBox("Text & output")
        tts_form = QFormLayout(tts_box)
        self.normalize_check = QCheckBox(
            "Normalize numbers & dates (requires the omnivoice[tn] extra)"
        )
        tts_form.addRow("", self.normalize_check)
        layout.addWidget(tts_box)

        vc_box = QGroupBox("Voice conversion")
        vc_form = QFormLayout(vc_box)
        self.chunk_spin = QSpinBox()
        self.chunk_spin.setRange(200, 2000)
        self.chunk_spin.setSingleStep(100)
        self.chunk_spin.setSuffix(" ms")
        self.context_spin = QSpinBox()
        self.context_spin.setRange(0, 500)
        self.context_spin.setSingleStep(20)
        self.context_spin.setSuffix(" ms")
        vc_hint = QLabel(
            "Used by Seed-VC/RVC. Shorter chunks reduce latency but can add "
            "artifacts; real-time conversion needs a CUDA GPU."
        )
        vc_hint.setObjectName("hint")
        vc_hint.setWordWrap(True)
        vc_form.addRow("Chunk size:", self.chunk_spin)
        vc_form.addRow("Context:", self.context_spin)
        vc_form.addRow(vc_hint)
        layout.addWidget(vc_box)

        download_box = QGroupBox("Model downloads")
        download_form = QFormLayout(download_box)
        self.hf_endpoint_edit = QLineEdit()
        self.hf_endpoint_edit.setPlaceholderText("https://hf-mirror.com (optional)")
        mirror_hint = QLabel(
            "Mirror used when huggingface.co is blocked. Takes effect after restart."
        )
        mirror_hint.setObjectName("hint")
        mirror_hint.setWordWrap(True)
        download_form.addRow("Download mirror:", self.hf_endpoint_edit)
        download_form.addRow(mirror_hint)
        layout.addWidget(download_box)
        layout.addStretch(1)
        return page

    # -- signals -----------------------------------------------------------
    def _connect_signals(self) -> None:
        self.transcript_ready.connect(self.transcript.append)
        self.status_changed.connect(self._set_status)
        self.latency_ready.connect(self._show_latency)
        self.voice_encoded.connect(self._on_voice_encoded)
        self.encode_failed.connect(self._on_encode_failed)
        self.generation_done.connect(self._on_generation_done)
        self.generation_failed.connect(self._on_generation_failed)

        self.upload_btn.clicked.connect(self._upload_voice)
        self.record_btn.clicked.connect(self._record_voice)
        self.delete_voice_btn.clicked.connect(self._delete_voice)
        self.voice_list.currentItemChanged.connect(self._voice_selected)
        self.speak_btn.clicked.connect(self._generate)
        self.play_btn.clicked.connect(self._play_last)
        self.save_btn.clicked.connect(self._save_last)
        self.live_btn.toggled.connect(self._toggle_live)

        self.speed_slider.valueChanged.connect(self._speed_changed)
        for widget in (
            self.steps_spin,
            self.vad_spin,
            self.silence_spin,
            self.max_utt_spin,
        ):
            widget.valueChanged.connect(self._settings_changed)
        for widget in (self.asr_combo, self.language_combo):
            widget.currentIndexChanged.connect(self._settings_changed)
        for widget in (self.mute_check, self.normalize_check):
            widget.toggled.connect(self._settings_changed)
        for widget in (self.input_combo, self.output_combo, self.monitor_combo):
            widget.currentIndexChanged.connect(self._settings_changed)

        self.engine_combo.currentIndexChanged.connect(self._engine_changed)
        for widget in (self.seed_repo_edit, self.rvc_model_edit, self.rvc_index_edit):
            widget.editingFinished.connect(self._settings_changed)
        self.hf_endpoint_edit.editingFinished.connect(self._settings_changed)
        for widget in (self.seed_voice_combo, self.rvc_f0_combo):
            widget.currentIndexChanged.connect(self._settings_changed)
        for widget in (
            self.vc_steps_spin,
            self.vc_pitch_spin,
            self.rvc_pitch_spin,
            self.rvc_index_spin,
            self.chunk_spin,
            self.context_spin,
        ):
            widget.valueChanged.connect(self._settings_changed)
        self.seed_repo_btn.clicked.connect(self._browse_seedvc_repo)
        self.rvc_model_btn.clicked.connect(self._browse_rvc_model)
        self.rvc_index_btn.clicked.connect(self._browse_rvc_index)
        self.conversion_started.connect(self._on_conversion_started)
        self.conversion_failed.connect(self._on_conversion_failed)
        self.live_status_changed.connect(self.live_status.setText)
        self.cable_btn.clicked.connect(self._install_vbcable)
        self.vbcable_status.connect(self.cable_label.setText)
        self.vbcable_done.connect(self._on_vbcable_done)
        self.vbcable_failed.connect(self._on_vbcable_failed)

        self.update_btn.clicked.connect(lambda: self._check_updates(manual=True))
        self.update_checked.connect(self._on_update_checked)
        self.update_failed.connect(self._on_update_failed)
        self.update_progress.connect(self._on_update_progress)
        self.update_ready.connect(self._on_update_ready)
        QTimer.singleShot(1500, lambda: self._check_updates(manual=False))

    # -- settings ----------------------------------------------------------
    def _load_settings(self) -> None:
        self._loading_settings = True
        try:
            self.speed_slider.setValue(int(round(self.config.tts_speed * 100)))
            self.steps_spin.setValue(self.config.tts_num_step)
            if self.config.asr_model in ASR_MODELS:
                self.asr_combo.setCurrentText(self.config.asr_model)
            index = self.language_combo.findData(self.config.asr_language)
            self.language_combo.setCurrentIndex(max(0, index))
            self.vad_spin.setValue(self.config.vad_aggressiveness)
            self.silence_spin.setValue(self.config.vad_silence_ms)
            self.max_utt_spin.setValue(int(self.config.max_utterance_s))
            self.mute_check.setChecked(self.config.mute_while_speaking)
            self.normalize_check.setChecked(self.config.normalize_text)
            engine_index = self.engine_combo.findData(self.config.engine)
            self.engine_combo.setCurrentIndex(max(0, engine_index))
            self.engine_stack.setCurrentIndex(self.engine_combo.currentIndex())
            self.seed_repo_edit.setText(self.config.seedvc_repo)
            self.vc_steps_spin.setValue(self.config.vc_diffusion_steps)
            self.vc_pitch_spin.setValue(self.config.vc_pitch_shift)
            self.rvc_model_edit.setText(self.config.rvc_model_path)
            self.rvc_index_edit.setText(self.config.rvc_index_path)
            if self.config.rvc_f0_method in ("rmvpe", "harvest", "crepe", "pm"):
                self.rvc_f0_combo.setCurrentText(self.config.rvc_f0_method)
            self.rvc_pitch_spin.setValue(self.config.rvc_pitch_shift)
            self.rvc_index_spin.setValue(self.config.rvc_index_rate)
            self.chunk_spin.setValue(self.config.vc_chunk_ms)
            self.context_spin.setValue(self.config.vc_context_ms)
            self.hf_endpoint_edit.setText(self.config.hf_endpoint)
            self._refresh_seed_voices()
        finally:
            self._loading_settings = False
        self._speed_changed(self.speed_slider.value())

    def _collect_settings(self) -> None:
        self.config.input_device = self._device_choice(self.input_combo)
        self.config.output_device = self._device_choice(self.output_combo)
        self.config.monitor_device = self._device_choice(self.monitor_combo)
        self.config.asr_model = self.asr_combo.currentText()
        self.config.asr_language = self.language_combo.currentData()
        self.config.tts_num_step = self.steps_spin.value()
        self.config.tts_speed = self.speed_slider.value() / 100.0
        self.config.vad_aggressiveness = self.vad_spin.value()
        self.config.vad_silence_ms = self.silence_spin.value()
        self.config.max_utterance_s = float(self.max_utt_spin.value())
        self.config.mute_while_speaking = self.mute_check.isChecked()
        self.config.normalize_text = self.normalize_check.isChecked()
        self.config.engine = self.engine_combo.currentData() or "omnivoice"
        self.config.seedvc_repo = self.seed_repo_edit.text().strip()
        self.config.vc_reference_voice = self.seed_voice_combo.currentText() or None
        self.config.vc_diffusion_steps = self.vc_steps_spin.value()
        self.config.vc_pitch_shift = self.vc_pitch_spin.value()
        self.config.rvc_model_path = self.rvc_model_edit.text().strip()
        self.config.rvc_index_path = self.rvc_index_edit.text().strip()
        self.config.rvc_f0_method = self.rvc_f0_combo.currentText()
        self.config.rvc_pitch_shift = self.rvc_pitch_spin.value()
        self.config.rvc_index_rate = self.rvc_index_spin.value()
        self.config.vc_chunk_ms = self.chunk_spin.value()
        self.config.vc_context_ms = self.context_spin.value()
        self.config.hf_endpoint = self.hf_endpoint_edit.text().strip()
        self.config.save()

    def _settings_changed(self, *_args) -> None:
        if self._loading_settings:
            return
        self._collect_settings()

    def _speed_changed(self, value: int) -> None:
        self.speed_value.setText(f"{value / 100:.2f}×")
        self._settings_changed()

    # -- devices -----------------------------------------------------------
    def _autoconfigure_devices(self) -> None:
        """Pick sensible defaults so regular users never need the device pickers."""
        try:
            outputs = [name for _index, name in list_devices("output")]
            inputs = [name for _index, name in list_devices("input")]
        except Exception:  # noqa: BLE001 - no audio devices available
            return

        def matches(hint: str, names: list[str]) -> bool:
            return any(hint.lower() in name.lower() for name in names)

        if not self.config.output_device or not matches(self.config.output_device, outputs):
            cable = next((name for name in outputs if "cable input" in name.lower()), None)
            if cable:
                self.config.output_device = cable
        if self.config.input_device and not matches(self.config.input_device, inputs):
            self.config.input_device = None
        if not self.config.monitor_device or not matches(self.config.monitor_device, outputs):
            try:
                default_name = sd.query_devices(kind="output")["name"]
            except Exception:  # noqa: BLE001
                default_name = None
            if default_name:
                match = next(
                    (name for name in outputs if name.startswith(default_name)), None
                )
                if match and match != self.config.output_device:
                    self.config.monitor_device = match
        self.config.save()

    def _refresh_cable_banner(self) -> None:
        try:
            outputs = [name for _index, name in list_devices("output")]
        except Exception:  # noqa: BLE001
            outputs = []
        has_cable = any("cable" in name.lower() for name in outputs)
        self.cable_banner.setVisible(not has_cable)

    def _install_vbcable(self) -> None:
        if os.name != "nt":
            webbrowser.open(VB_CABLE_PAGE)
            return
        answer = QMessageBox.question(
            self,
            "Install VB-Cable",
            "This downloads the official VB-Cable driver from vb-audio.com and "
            "starts its installer. Windows will ask for administrator permission, "
            "then the driver installs by itself.\n\nInstall it now?",
        )
        if answer != QMessageBox.Yes:
            return

        self.cable_btn.setEnabled(False)

        def work() -> None:
            try:
                install_vbcable(on_status=self.vbcable_status.emit)
            except Exception as exc:  # noqa: BLE001 - reported in the UI
                self.vbcable_failed.emit(str(exc))
                return
            self.vbcable_done.emit()

        threading.Thread(target=work, name="vbcable-install", daemon=True).start()

    def _on_vbcable_done(self) -> None:
        self.cable_btn.setEnabled(True)
        QMessageBox.information(
            self,
            "Restart required",
            "VB-Cable is installed. Restart Windows, then choose "
            "“CABLE Output” as the microphone in WhatsApp.",
        )
        self._refresh_cable_banner()

    def _on_vbcable_failed(self, message: str) -> None:
        self.cable_btn.setEnabled(True)
        QMessageBox.critical(self, "Could not install VB-Cable", message)

    def _fill_devices(
        self,
        combo: QComboBox,
        kind: str,
        current: str | None,
        *,
        none_label: bool = False,
        default_label: bool = True,
    ) -> None:
        combo.clear()
        if none_label:
            combo.addItem(NONE_LABEL)
        if default_label:
            combo.addItem(DEFAULT_LABEL)
        for _index, name in list_devices(kind):
            combo.addItem(name)
        if current:
            index = combo.findText(current)
            if index < 0:
                index = combo.findText(current, Qt.MatchStartsWith)
            if index >= 0:
                combo.setCurrentIndex(index)

    def _device_choice(self, combo: QComboBox) -> str | None:
        text = combo.currentText()
        if not text or text in (DEFAULT_LABEL, NONE_LABEL):
            return None
        return text

    # -- voices ------------------------------------------------------------
    def _refresh_voice_list(self) -> None:
        self.voice_list.blockSignals(True)
        self.voice_list.clear()
        for name in self.voices.names():
            item = QListWidgetItem(name)
            self.voice_list.addItem(item)
            if name == self.voices.active:
                self.voice_list.setCurrentItem(item)
        self.voice_list.blockSignals(False)
        self._refresh_seed_voices()

    def _voice_selected(self, current: QListWidgetItem | None, _previous) -> None:
        if current is not None:
            self.voices.set_active(current.text())
            self._set_status(f"Voice: {current.text()}")

    def _upload_voice(self) -> None:
        if self._busy or self.pipeline is not None:
            QMessageBox.information(
                self, "Not now", "Finish the current task or stop the call first."
            )
            return
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Choose reference audio",
            "",
            "Audio (*.wav *.flac *.mp3 *.ogg *.m4a *.aac)",
        )
        if path:
            self._encode_reference(path)

    def _record_voice(self) -> None:
        if self._busy or self.pipeline is not None:
            QMessageBox.information(
                self, "Not now", "Finish the current task or stop the call first."
            )
            return
        dialog = RecordDialog(
            device=resolve_device("input", self.config.input_device), parent=self
        )
        if dialog.exec() == QDialog.Accepted and dialog.wav_path:
            self._encode_reference(dialog.wav_path)

    def _encode_reference(self, wav_path: str) -> None:
        name, ok = QInputDialog.getText(
            self, "Voice name", "Name for this voice:", text=Path(wav_path).stem
        )
        if not ok or not name.strip():
            return
        ref_text, ok = QInputDialog.getMultiLineText(
            self,
            "Reference transcript",
            "Transcript of the sample (optional; leave empty to auto-transcribe):",
        )
        if not ok:
            return

        profile = VoiceProfile(name=name.strip())
        self._set_busy(
            True, "Encoding voice… (the first run loads the model, this can take a while)"
        )

        def work() -> None:
            try:
                prompt = self.service.encode_voice(
                    wav_path, ref_text.strip() or None
                )
                self.voices.add(profile, Path(wav_path), prompt)
            except Exception as exc:  # noqa: BLE001 - reported in the UI
                self.encode_failed.emit(str(exc))
                return
            self.voice_encoded.emit(profile.name)

        threading.Thread(target=work, name="encode-voice", daemon=True).start()

    def _on_voice_encoded(self, name: str) -> None:
        self.voices.set_active(name)
        self._set_busy(False, f"Voice “{name}” added")
        self._refresh_voice_list()
        self._refresh_enabled()

    def _on_encode_failed(self, message: str) -> None:
        self._set_busy(False, "Encoding failed")
        QMessageBox.critical(self, "Could not add voice", message)
        self._refresh_enabled()

    def _delete_voice(self) -> None:
        item = self.voice_list.currentItem()
        if item is None:
            return
        name = item.text()
        if (
            QMessageBox.question(
                self, "Delete voice", f"Delete “{name}” from your voice library?"
            )
            != QMessageBox.Yes
        ):
            return
        self.voices.remove(name)
        self.service.forget(name)
        self._refresh_voice_list()
        self._set_status("Voice deleted")

    # -- generation --------------------------------------------------------
    def _generate(self) -> None:
        text = self.input_text.toPlainText().strip()
        if not text:
            self._set_status("Type something first")
            return
        if self._busy:
            return
        self._set_busy(True, "Generating speech…")
        worker = GenerateWorker(
            self.service,
            text,
            self.voices.active_profile(),
            num_step=self.steps_spin.value(),
            speed=self.speed_slider.value() / 100.0,
            normalize_text=self.normalize_check.isChecked(),
            on_done=self.generation_done.emit,
            on_error=self.generation_failed.emit,
        )
        worker.start()

    def _on_generation_done(self, audio) -> None:
        self.last_audio = np.asarray(audio, dtype=np.float32)
        self._set_busy(False, "Generated")
        self._refresh_enabled()
        self._play_last()

    def _on_generation_failed(self, message: str) -> None:
        self._set_busy(False, "Generation failed")
        QMessageBox.critical(self, "Could not generate speech", message)
        self._refresh_enabled()

    def _play_last(self) -> None:
        if self.last_audio is None:
            return
        try:
            sd.stop()
            sd.play(
                self.last_audio,
                MODEL_RATE,
                device=resolve_device("output", self.config.monitor_device),
            )
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Playback", str(exc))

    def _save_last(self) -> None:
        if self.last_audio is None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Save WAV", "omnivoice.wav", "WAV (*.wav);;All files (*)"
        )
        if not path:
            return
        sf.write(path, self.last_audio, MODEL_RATE)
        self._set_status(f"Saved {Path(path).name}")

    # -- live pipeline -----------------------------------------------------
    def _toggle_live(self, checked: bool) -> None:
        if checked:
            self._collect_settings()
            if self.config.engine == "omnivoice":
                self._start_tts_pipeline()
            else:
                self._start_conversion()
        else:
            if self.pipeline is not None:
                self.pipeline.stop()
                self.pipeline = None
            self.live_status.setText("Idle")
            self._refresh_enabled()

    def _start_tts_pipeline(self) -> None:
        try:
            self.pipeline = LivePipeline(
                self.config,
                self.voices,
                service=self.service,
                on_transcript=self.transcript_ready.emit,
                on_status=self.live_status_changed.emit,
                on_latency=self.latency_ready.emit,
            )
            self.pipeline.start()
        except Exception as exc:  # noqa: BLE001 - surface to the user
            self.pipeline = None
            self._uncheck_live()
            QMessageBox.critical(self, "Could not start", str(exc))
        self._refresh_enabled()

    def _start_conversion(self) -> None:
        converter = self._build_converter()
        if converter is None:
            self._uncheck_live()
            return
        self._set_busy(True, f"Loading {converter.name}…")

        def work() -> None:
            try:
                pipeline = ConversionPipeline(
                    self.config,
                    converter,
                    on_status=self.live_status_changed.emit,
                    on_latency=self.latency_ready.emit,
                )
                pipeline.start()
            except Exception as exc:  # noqa: BLE001 - reported through the signal
                self.conversion_failed.emit(str(exc))
                return
            self._pending_pipeline = pipeline
            self.conversion_started.emit()

        threading.Thread(target=work, name="conversion-start", daemon=True).start()

    def _build_converter(self):
        if self.config.engine == "seedvc":
            profile = self.voices.get(self.config.vc_reference_voice or "")
            if profile is None or not profile.ref_audio:
                QMessageBox.warning(
                    self,
                    "No reference voice",
                    "Add a voice sample in Voice Studio first, then pick it on the Seed-VC page.",
                )
                return None
            return SeedVcConverter(
                reference_wav=profile.ref_audio,
                repo_path=self.config.seedvc_repo or None,
                diffusion_steps=self.config.vc_diffusion_steps,
                pitch_shift=self.config.vc_pitch_shift,
            )
        if not self.config.rvc_model_path:
            QMessageBox.warning(self, "No RVC model", "Choose an RVC .pth model first.")
            return None
        return RvcConverter(
            model_path=self.config.rvc_model_path,
            index_path=self.config.rvc_index_path,
            pitch_shift=self.config.rvc_pitch_shift,
            f0_method=self.config.rvc_f0_method,
            index_rate=self.config.rvc_index_rate / 100.0,
        )

    def _on_conversion_started(self) -> None:
        self.pipeline = self._pending_pipeline
        self._pending_pipeline = None
        self._set_busy(False, "Live")

    def _on_conversion_failed(self, message: str) -> None:
        self._pending_pipeline = None
        self._uncheck_live()
        self._set_busy(False, "Conversion failed")
        QMessageBox.critical(self, "Could not start voice conversion", message)
        self._refresh_enabled()

    def _uncheck_live(self) -> None:
        self.live_btn.blockSignals(True)
        self.live_btn.setChecked(False)
        self.live_btn.blockSignals(False)

    def _engine_changed(self, index: int) -> None:
        self.engine_stack.setCurrentIndex(index)
        self._settings_changed()

    def _browse_seedvc_repo(self) -> None:
        path = QFileDialog.getExistingDirectory(
            self, "Seed-VC repository folder", self.seed_repo_edit.text()
        )
        if path:
            self.seed_repo_edit.setText(path)
            self._settings_changed()

    def _browse_rvc_model(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "RVC model", self.rvc_model_edit.text(), "RVC model (*.pth)"
        )
        if path:
            self.rvc_model_edit.setText(path)
            self._settings_changed()

    def _browse_rvc_index(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "RVC index", self.rvc_index_edit.text(), "RVC index (*.index)"
        )
        if path:
            self.rvc_index_edit.setText(path)
            self._settings_changed()

    def _refresh_seed_voices(self) -> None:
        current = (
            self.seed_voice_combo.currentText()
            or self.config.vc_reference_voice
            or self.voices.active
        )
        self.seed_voice_combo.blockSignals(True)
        self.seed_voice_combo.clear()
        for name in self.voices.names():
            profile = self.voices.get(name)
            if profile is not None and profile.ref_audio:
                self.seed_voice_combo.addItem(name)
        if current:
            index = self.seed_voice_combo.findText(current)
            if index >= 0:
                self.seed_voice_combo.setCurrentIndex(index)
        self.seed_voice_combo.blockSignals(False)

    def _show_latency(self, seconds: float) -> None:
        self.latency_label.setText(f"Latency: {seconds:.2f} s")
        color = "#B00020" if seconds > 2.0 else "#1B7F3B"
        self.latency_label.setStyleSheet(f"color: {color};")

    # -- updates -----------------------------------------------------------
    def _check_updates(self, manual: bool) -> None:
        if self._update_busy:
            return
        self._update_busy = True
        self.update_btn.setEnabled(False)

        def work() -> None:
            try:
                info = check_for_update()
            except Exception as exc:  # noqa: BLE001 - reported in the UI
                self.update_failed.emit(str(exc) if manual else "")
                return
            self.update_checked.emit(info, manual)

        threading.Thread(target=work, name="update-check", daemon=True).start()

    def _on_update_checked(self, info, manual: bool) -> None:
        self._update_busy = False
        self._refresh_enabled()
        if info is None:
            if manual:
                QMessageBox.information(
                    self,
                    "Up to date",
                    f"vv2 {__version__} (build {current_build()}) is the latest version.",
                )
            return
        details = f"vv2 {info.version} is available (build {info.build})."
        if info.notes:
            details += f"\n\n{info.notes}"
        if QMessageBox.question(
            self, "Update available", details + "\n\nDownload and install it now?"
        ) == QMessageBox.Yes:
            self._download_update(info)

    def _download_update(self, info: UpdateInfo) -> None:
        dialog = QProgressDialog("Downloading the update…", None, 0, 100, self)
        dialog.setWindowTitle("Updating vv2")
        dialog.setWindowModality(Qt.WindowModal)
        dialog.setMinimumDuration(0)
        dialog.setAutoClose(False)
        dialog.setAutoReset(False)
        dialog.setCancelButton(None)
        dialog.setValue(0)
        dialog.show()
        self._update_progress = dialog

        def work() -> None:
            try:
                path = download_update(
                    info,
                    on_progress=lambda done, total: self.update_progress.emit(
                        done, total
                    ),
                )
            except Exception as exc:  # noqa: BLE001 - reported in the UI
                self.update_failed.emit(f"Update failed: {exc}")
                return
            self.update_ready.emit(str(path))

        threading.Thread(target=work, name="update-download", daemon=True).start()

    def _on_update_progress(self, done: int, total: int) -> None:
        dialog = self._update_progress
        if dialog is None:
            return
        if total > 0:
            dialog.setMaximum(total)
            dialog.setValue(done)
        else:
            dialog.setMaximum(0)

    def _on_update_ready(self, path: str) -> None:
        self._close_update_progress()
        self._update_busy = False
        self._refresh_enabled()
        if not getattr(sys, "frozen", False):
            QMessageBox.information(
                self,
                "Update downloaded",
                f"Saved to:\n{path}\n\n"
                "Development builds don't install updates automatically.",
            )
            return
        if QMessageBox.question(
            self,
            "Update ready",
            "vv2 will close and reopen to finish the update. Continue?",
        ) != QMessageBox.Yes:
            return
        try:
            launch_update(Path(path))
        except Exception as exc:  # noqa: BLE001
            QMessageBox.critical(self, "Update", str(exc))
            return
        QApplication.quit()

    def _on_update_failed(self, message: str) -> None:
        self._update_busy = False
        self._close_update_progress()
        self._refresh_enabled()
        if message:
            QMessageBox.warning(self, "Update", message)

    def _close_update_progress(self) -> None:
        if self._update_progress is not None:
            self._update_progress.close()
            self._update_progress = None

    # -- state helpers -----------------------------------------------------
    def _set_status(self, text: str) -> None:
        self.status_pill.setText(text)

    def _set_busy(self, busy: bool, message: str = "") -> None:
        self._busy = busy
        if message:
            self._set_status(message)
        self._refresh_enabled()

    def _refresh_enabled(self) -> None:
        live = self.pipeline is not None
        studio_enabled = not self._busy and not live

        for widget in (
            self.upload_btn,
            self.record_btn,
            self.delete_voice_btn,
            self.speak_btn,
            self.steps_spin,
            self.speed_slider,
            self.input_text,
        ):
            widget.setEnabled(studio_enabled)

        self.voice_list.setEnabled(not self._busy)
        self.play_btn.setEnabled(self.last_audio is not None and not self._busy)
        self.save_btn.setEnabled(self.last_audio is not None and not self._busy)
        self.live_btn.setEnabled(not self._busy)
        self.live_btn.setText("Stop call" if live else "Go Live")
        self.update_btn.setEnabled(not self._busy and not live and not self._update_busy)

        for widget in (
            self.input_combo,
            self.output_combo,
            self.monitor_combo,
            self.asr_combo,
            self.language_combo,
            self.vad_spin,
            self.silence_spin,
            self.max_utt_spin,
            self.mute_check,
            self.normalize_check,
            self.engine_combo,
            self.seed_voice_combo,
            self.seed_repo_edit,
            self.seed_repo_btn,
            self.vc_steps_spin,
            self.vc_pitch_spin,
            self.rvc_model_edit,
            self.rvc_model_btn,
            self.rvc_index_edit,
            self.rvc_index_btn,
            self.rvc_f0_combo,
            self.rvc_pitch_spin,
            self.rvc_index_spin,
            self.chunk_spin,
            self.context_spin,
            self.hf_endpoint_edit,
        ):
            widget.setEnabled(not live and not self._busy)

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt API
        if self.pipeline is not None:
            self.pipeline.stop()
            self.pipeline = None
        super().closeEvent(event)
