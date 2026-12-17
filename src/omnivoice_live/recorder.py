from __future__ import annotations

import threading
from typing import Callable

import numpy as np
import sounddevice as sd


class MicRecorder:
    """Records microphone audio into memory, with a live level callback."""

    def __init__(self, device=None, on_level: Callable[[float], None] | None = None):
        self.device = device
        self.on_level = on_level or (lambda _level: None)
        self._frames: list[np.ndarray] = []
        self._lock = threading.Lock()
        self._stream = None
        self._rate = 16000

    @property
    def rate(self) -> int:
        return self._rate

    def start(self) -> None:
        if self._stream is not None:
            return
        info = sd.query_devices(self.device, "input")
        self._rate = int(info["default_samplerate"])
        with self._lock:
            self._frames = []
        self._stream = sd.InputStream(
            samplerate=self._rate,
            channels=1,
            dtype="float32",
            device=self.device,
            callback=self._callback,
        )
        self._stream.start()

    def _callback(self, indata, frames, time_info, status) -> None:
        if status:
            print(f"[recorder] {status}")
        block = indata[:, 0].copy()
        with self._lock:
            self._frames.append(block)
        rms = float(np.sqrt(np.mean(block**2)) + 1e-9)
        self.on_level(min(1.0, rms * 6.0))

    def stop(self) -> tuple[np.ndarray, int]:
        if self._stream is not None:
            self._stream.stop()
            self._stream.close()
            self._stream = None
        with self._lock:
            audio = (
                np.concatenate(self._frames)
                if self._frames
                else np.zeros(1, dtype=np.float32)
            )
            self._frames = []
        return audio, self._rate
