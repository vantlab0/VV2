from __future__ import annotations

import queue
import threading

import numpy as np
import sounddevice as sd
import soxr

MODEL_RATE = 24000
VAD_RATE = 16000


def list_devices(kind: str) -> list[tuple[int, str]]:
    """List input or output devices as (index, "name (host API)")."""
    if kind not in ("input", "output"):
        raise ValueError("kind must be 'input' or 'output'")
    hostapis = sd.query_hostapis()
    devices: list[tuple[int, str]] = []
    for index, device in enumerate(sd.query_devices()):
        channels = (
            device["max_input_channels"]
            if kind == "input"
            else device["max_output_channels"]
        )
        if channels <= 0:
            continue
        host = hostapis[device["hostapi"]]["name"]
        devices.append((index, f"{device['name']} ({host})"))
    return devices


def resolve_device(kind: str, name_hint: str | None) -> int | None:
    """Find a device by case-insensitive substring, preferring WASAPI on Windows."""
    if not name_hint:
        return None
    hint = name_hint.lower()
    hostapis = sd.query_hostapis()
    matches: list[tuple[int, int]] = []
    for index, device in enumerate(sd.query_devices()):
        channels = (
            device["max_input_channels"]
            if kind == "input"
            else device["max_output_channels"]
        )
        if channels <= 0 or hint not in device["name"].lower():
            continue
        host = hostapis[device["hostapi"]]["name"].lower()
        matches.append((0 if "wasapi" in host else 1, index))
    if not matches:
        return None
    matches.sort()
    return matches[0][1]


class MicCapture:
    """Captures mono float32 audio and delivers ~30 ms blocks at 16 kHz."""

    def __init__(
        self,
        on_block,
        device=None,
        target_rate: int = VAD_RATE,
        block_ms: int = 30,
    ):
        self._on_block = on_block
        self.target_rate = target_rate
        info = sd.query_devices(device, "input")
        default_rate = int(info["default_samplerate"])
        try:
            self.capture_rate = target_rate
            self._stream = self._make_stream(device, target_rate, block_ms)
        except Exception:
            # Shared-mode WASAPI often only accepts the device mix rate.
            self.capture_rate = default_rate
            self._stream = self._make_stream(device, default_rate, block_ms)

    def _make_stream(self, device, rate: int, block_ms: int):
        blocksize = max(1, int(rate * block_ms / 1000))
        return sd.InputStream(
            samplerate=rate,
            blocksize=blocksize,
            channels=1,
            dtype="float32",
            device=device,
            callback=self._callback,
        )

    def _callback(self, indata, frames, time_info, status) -> None:
        if status:
            print(f"[capture] {status}")
        block = indata[:, 0].copy()
        if self.capture_rate != self.target_rate:
            block = soxr.resample(block, self.capture_rate, self.target_rate)
        self._on_block(block)

    def start(self) -> None:
        self._stream.start()

    def stop(self) -> None:
        self._stream.stop()
        self._stream.close()


class Playback:
    """Plays 24 kHz model audio through the virtual mic (and optionally headphones)."""

    def __init__(self, output_device=None, monitor_device=None):
        info = sd.query_devices(output_device, "output")
        self.output_rate = int(info["default_samplerate"])
        self._queue: queue.Queue = queue.Queue()
        self._playing = threading.Event()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="playback", daemon=True)
        self._stream = sd.OutputStream(
            samplerate=self.output_rate,
            channels=1,
            dtype="float32",
            device=output_device,
        )
        self._monitor = None
        if monitor_device is not None and monitor_device != output_device:
            self._monitor = sd.OutputStream(
                samplerate=self.output_rate,
                channels=1,
                dtype="float32",
                device=monitor_device,
            )

    def start(self) -> None:
        self._stream.start()
        if self._monitor is not None:
            self._monitor.start()
        self._thread.start()

    def enqueue(self, samples: np.ndarray, sample_rate: int = MODEL_RATE) -> None:
        samples = np.asarray(samples, dtype=np.float32).reshape(-1)
        if sample_rate != self.output_rate:
            samples = soxr.resample(samples, sample_rate, self.output_rate)
        self._queue.put(samples)

    def is_playing(self) -> bool:
        return self._playing.is_set() or not self._queue.empty()

    def pending(self) -> int:
        """Number of audio chunks waiting to be played."""
        return self._queue.qsize()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                item = self._queue.get(timeout=0.1)
            except queue.Empty:
                continue
            if item is None:
                return
            self._playing.set()
            try:
                data = item.reshape(-1, 1)
                self._stream.write(data)
                if self._monitor is not None:
                    self._monitor.write(data)
            except Exception as exc:  # noqa: BLE001 - keep the thread alive
                print(f"[playback] {exc}")
            finally:
                if self._queue.empty():
                    self._playing.clear()

    def stop(self) -> None:
        self._stop.set()
        self._queue.put(None)
        if self._thread.is_alive():
            self._thread.join(timeout=5)
        for stream in (self._stream, self._monitor):
            if stream is None:
                continue
            try:
                stream.stop()
                stream.close()
            except Exception as exc:  # noqa: BLE001 - best effort on shutdown
                print(f"[playback] {exc}")
