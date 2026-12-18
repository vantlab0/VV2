from __future__ import annotations

import os
import threading

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
)

from .theme import STYLESHEET, primary_button
from .config import hf_home


class WelcomeDialog(QDialog):
    """First-run welcome: explains the app and asks for consent."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Welcome to vv2")
        self.setStyleSheet(STYLESHEET)
        self.setMinimumWidth(540)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(14)

        title = QLabel("Welcome to vv2")
        title.setObjectName("dialogTitle")

        intro = QLabel(
            "Speak in a cloned voice on calls, or type text and hear it spoken.\n\n"
            "It takes three steps:\n"
            "    1.  Add a voice sample (record or upload 5–15 seconds).\n"
            "    2.  Type something, or open Live Call to speak.\n"
            "    3.  Press Speak.\n\n"
            "For calls, install the free VB-Cable virtual audio device and select it "
            "as the microphone in WhatsApp. The app detects it for you."
        )
        intro.setWordWrap(True)

        self.consent = QCheckBox(
            "I will only use voices I own or have permission to use."
        )

        buttons = QHBoxLayout()
        self.exit_btn = QPushButton("Exit")
        self.continue_btn = primary_button("Get started")
        self.continue_btn.setEnabled(False)
        buttons.addStretch(1)
        buttons.addWidget(self.exit_btn)
        buttons.addWidget(self.continue_btn)

        layout.addWidget(title)
        layout.addWidget(intro)
        layout.addWidget(self.consent)
        layout.addLayout(buttons)

        self.consent.toggled.connect(self.continue_btn.setEnabled)
        self.exit_btn.clicked.connect(self.reject)
        self.continue_btn.clicked.connect(self.accept)


class _DownloadSignals(QObject):
    done = Signal(str)
    failed = Signal(str)


def is_model_cached() -> bool:
    """True if the OmniVoice weights are already in the Hugging Face cache."""
    try:
        from huggingface_hub import snapshot_download

        snapshot_download("k2-fsa/OmniVoice", local_files_only=True)
        return True
    except Exception:  # noqa: BLE001 - any error means "not ready"
        return False


class ModelDownloadDialog(QDialog):
    """Downloads the OmniVoice weights with a busy indicator."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Preparing the voice model")
        self.setStyleSheet(STYLESHEET)
        self.setModal(True)
        self.setMinimumWidth(500)
        self._downloading = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(12)

        title = QLabel("One-time voice model download")
        title.setObjectName("dialogTitle")
        self.status = QLabel(
            "OmniVoice needs to download its voice model once. "
            "This can take several minutes on a slow connection."
        )
        self.status.setWordWrap(True)
        self.status.setObjectName("hint")

        self.progress = QProgressBar()
        self.progress.setRange(0, 0)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.retry_btn = primary_button("Retry")
        self.retry_btn.hide()
        self.continue_btn = primary_button("Continue")
        self.continue_btn.setEnabled(False)
        buttons.addWidget(self.retry_btn)
        buttons.addWidget(self.continue_btn)

        layout.addWidget(title)
        layout.addWidget(self.status)
        layout.addWidget(self.progress)
        layout.addLayout(buttons)

        self._signals = _DownloadSignals(self)
        self._signals.done.connect(self._on_done)
        self._signals.failed.connect(self._on_failed)
        self._size_timer = QTimer(self)
        self._size_timer.timeout.connect(self._update_size)
        self.retry_btn.clicked.connect(self._start)
        self.continue_btn.clicked.connect(self.accept)
        self._start()

    def _start(self) -> None:
        self.retry_btn.hide()
        self.continue_btn.setEnabled(False)
        self.progress.setRange(0, 0)
        endpoint = os.environ.get("HF_ENDPOINT")
        where = f" from {endpoint}" if endpoint else ""
        self.status.setText(
            f"Downloading the voice model{where}… This happens once and can take several minutes."
        )
        self._downloading = True
        self._size_timer.start(2000)
        threading.Thread(target=self._download, name="model-download", daemon=True).start()

    def _cache_size(self) -> int:
        total = 0
        root = hf_home() / "hub"
        if not root.exists():
            return 0
        for path in root.rglob("*"):
            try:
                if path.is_file() and "blobs" in path.parts:
                    total += path.stat().st_size
            except OSError:
                pass
        return total

    def _update_size(self) -> None:
        if not self._downloading:
            self._size_timer.stop()
            return
        size = self._cache_size()
        if size:
            self.status.setText(
                f"Downloading the voice model… {size / 1024**3:.2f} GiB on disk so far. "
                "This happens once and can take a while."
            )

    def _download(self) -> None:
        try:
            from huggingface_hub import snapshot_download

            snapshot_download("k2-fsa/OmniVoice")
        except Exception as exc:  # noqa: BLE001 - shown to the user
            self._signals.failed.emit(str(exc))
            return
        self._signals.done.emit("")

    def _on_done(self, _path: str) -> None:
        self._downloading = False
        self._size_timer.stop()
        self.progress.setRange(0, 1)
        self.progress.setValue(1)
        self.status.setText("The voice model is ready.")
        self.continue_btn.setEnabled(True)

    def _on_failed(self, message: str) -> None:
        self._downloading = False
        self._size_timer.stop()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.status.setText(f"Download failed: {message}")
        self.retry_btn.show()

    def reject(self) -> None:
        # Keep the dialog (and the signals object the download thread emits on)
        # alive until the download finishes.
        if self._downloading:
            return
        super().reject()


def ensure_model_ready(parent=None) -> bool:
    """Returns True when the model is cached (downloading it if needed)."""
    if is_model_cached():
        return True
    dialog = ModelDownloadDialog(parent)
    return dialog.exec() == QDialog.Accepted
