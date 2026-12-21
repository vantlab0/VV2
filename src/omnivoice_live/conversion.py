from __future__ import annotations

import os
import queue
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable, Protocol

import numpy as np
import soundfile as sf

from .audio_io import MicCapture, Playback, resolve_device


class VoiceConverter(Protocol):
    name: str
    output_rate: int

    def load(self) -> None: ...
    def convert(self, audio: np.ndarray, sample_rate: int) -> np.ndarray: ...


def _has_cuda() -> bool:
    try:
        import torch

        return torch.cuda.is_available()
    except Exception:  # noqa: BLE001 - torch is a hard dependency in practice
        return False


class SeedVcConverter:
    """Zero-shot voice conversion with Seed-VC.

    Requires a clone of https://github.com/Plachtaa/seed-vc with its
    requirements installed; point ``repo_path`` at the clone.
    """

    name = "Seed-VC"
    output_rate = 22050

    def __init__(
        self,
        reference_wav: str,
        repo_path: str | None = None,
        diffusion_steps: int = 8,
        pitch_shift: int = 0,
        device: str | None = None,
    ):
        self.reference_wav = reference_wav
        self.repo_path = repo_path
        self.diffusion_steps = diffusion_steps
        self.pitch_shift = pitch_shift
        self.device = device
        self.wrapper = None

    def load(self) -> None:
        if self.wrapper is not None:
            return
        if self.repo_path:
            repo = str(Path(self.repo_path).expanduser().resolve())
            if repo not in sys.path:
                sys.path.insert(0, repo)
        try:
            from seed_vc_wrapper import SeedVCWrapper
        except ImportError as exc:
            raise RuntimeError(
                "Seed-VC is not available. Clone https://github.com/Plachtaa/seed-vc, "
                "install its requirements, and point the Seed-VC folder setting at "
                "the clone."
            ) from exc

        import torch

        if self.device:
            device = torch.device(self.device)
        elif torch.cuda.is_available():
            device = torch.device("cuda")
        elif getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
            device = torch.device("mps")
        else:
            device = torch.device("cpu")
        # SeedVCWrapper expects a torch.device (it uses device.type internally).
        self.wrapper = SeedVCWrapper(device=device)

    def convert(self, audio: np.ndarray, sample_rate: int) -> np.ndarray:
        if self.wrapper is None:
            self.load()
        fd, in_path = tempfile.mkstemp(suffix=".wav", prefix="ovc_seed_in_")
        os.close(fd)
        try:
            sf.write(in_path, np.asarray(audio, dtype=np.float32), sample_rate)
            result = self.wrapper.convert_voice(
                source=in_path,
                target=self.reference_wav,
                diffusion_steps=self.diffusion_steps,
                pitch_shift=self.pitch_shift,
                stream_output=False,
            )
        finally:
            Path(in_path).unlink(missing_ok=True)
        if result is None:
            raise RuntimeError("Seed-VC returned no audio.")
        return np.asarray(result, dtype=np.float32).reshape(-1)


class RvcConverter:
    """Voice conversion with a trained RVC model (.pth + optional .index)."""

    name = "RVC"
    output_rate = 40000

    def __init__(
        self,
        model_path: str,
        index_path: str = "",
        pitch_shift: int = 0,
        f0_method: str = "rmvpe",
        index_rate: float = 0.5,
        protect: float = 0.33,
        device: str | None = None,
        version: str = "v2",
    ):
        self.model_path = model_path
        self.index_path = index_path
        self.pitch_shift = pitch_shift
        self.f0_method = f0_method
        self.index_rate = index_rate
        self.protect = protect
        self.device = device
        self.version = version
        self.rvc = None

    def load(self) -> None:
        if self.rvc is not None:
            return
        try:
            from rvc_python.infer import RVCInference
        except ImportError as exc:
            raise RuntimeError(
                "RVC is not installed. Run: pip install rvc-python "
                "(the rvc-python package pulls in its own audio stack)."
            ) from exc

        device = self.device or ("cuda:0" if _has_cuda() else "cpu:0")
        self.rvc = RVCInference(
            device=device,
            model_path=self.model_path,
            index_path=self.index_path,
            version=self.version,
        )
        self.rvc.set_params(
            f0method=self.f0_method,
            f0up_key=int(self.pitch_shift),
            index_rate=float(self.index_rate),
            protect=float(self.protect),
        )
        self.output_rate = int(self.rvc.vc.tgt_sr)

    def convert(self, audio: np.ndarray, sample_rate: int) -> np.ndarray:
        if self.rvc is None:
            self.load()
        fd_in, in_path = tempfile.mkstemp(suffix=".wav", prefix="ovc_rvc_in_")
        os.close(fd_in)
        fd_out, out_path = tempfile.mkstemp(suffix=".wav", prefix="ovc_rvc_out_")
        os.close(fd_out)
        try:
            sf.write(in_path, np.asarray(audio, dtype=np.float32), sample_rate)
            self.rvc.infer_file(in_path, out_path)
            converted, rate = sf.read(out_path, dtype="float32")
            self.output_rate = int(rate)
        finally:
            Path(in_path).unlink(missing_ok=True)
            Path(out_path).unlink(missing_ok=True)
        return np.asarray(converted, dtype=np.float32).reshape(-1)


class ConversionWorker(threading.Thread):
    """Consumes mic blocks, converts them in chunks and feeds playback."""

    def __init__(
        self,
        converter: VoiceConverter,
        playback: Playback,
        sample_rate: int = 16000,
        chunk_ms: int = 800,
        context_ms: int = 120,
        max_pending_chunks: int = 6,
        on_status: Callable[[str], None] | None = None,
        on_latency: Callable[[float], None] | None = None,
    ):
        super().__init__(name="voice-conversion", daemon=True)
        self.converter = converter
        self.playback = playback
        self.sample_rate = sample_rate
        self.chunk_samples = max(1, int(sample_rate * chunk_ms / 1000))
        self.context_samples = max(0, int(sample_rate * context_ms / 1000))
        self.max_pending_chunks = max_pending_chunks
        self.on_status = on_status or (lambda _status: None)
        self.on_latency = on_latency or (lambda _seconds: None)

        self._queue: queue.Queue = queue.Queue(maxsize=120)
        self._stopping = threading.Event()
        self._buffer = np.empty(0, dtype=np.float32)
        self._context = np.empty(0, dtype=np.float32)
        self._tail = np.empty(0, dtype=np.float32)

    def submit(self, block: np.ndarray) -> None:
        try:
            self._queue.put_nowait(block)
        except queue.Full:
            # Drop the oldest block so latency stays bounded.
            try:
                self._queue.get_nowait()
            except queue.Empty:
                pass
            try:
                self._queue.put_nowait(block)
            except queue.Full:
                pass

    def run(self) -> None:
        try:
            self.converter.load()
        except Exception as exc:  # noqa: BLE001 - surfaced in the UI
            self.on_status(f"Converter failed: {exc}")
            return
        self.on_status(f"Live ({self.converter.name})")

        while not self._stopping.is_set():
            try:
                block = self._queue.get(timeout=0.1)
            except queue.Empty:
                continue
            if block is None:
                break
            self._buffer = np.concatenate([self._buffer, block])
            while self._buffer.size >= self.chunk_samples:
                chunk = self._buffer[: self.chunk_samples]
                self._buffer = self._buffer[self.chunk_samples :]
                self._process(chunk)
        self._flush_tail()

    def _process(self, chunk: np.ndarray) -> None:
        if self.playback.pending() > self.max_pending_chunks:
            self.on_status("Skipping audio: conversion is slower than real time")
            return
        started = time.perf_counter()
        source = (
            np.concatenate([self._context, chunk])
            if self.context_samples
            else chunk
        )
        try:
            converted = self.converter.convert(source, self.sample_rate)
        except Exception as exc:  # noqa: BLE001 - keep the live loop alive
            self.on_status(f"Conversion error: {exc}")
            return
        if self.context_samples:
            self._context = source[-self.context_samples :].copy()

        keep = int(len(converted) * len(chunk) / max(1, len(source)))
        out = converted[-keep:] if keep > 0 else converted
        self._emit(out)
        self.on_latency(time.perf_counter() - started)

    def _emit(self, out: np.ndarray) -> None:
        if out.size == 0:
            return
        rate = self.converter.output_rate
        fade = min(int(0.04 * rate), out.size)
        if self._tail.size == 0 or fade == 0:
            self.playback.enqueue(out, rate)
            self._tail = np.empty(0, dtype=np.float32)
            return
        if out.size <= fade:
            self.playback.enqueue(out, rate)
            self._tail = np.empty(0, dtype=np.float32)
            return
        n = min(fade, self._tail.size)
        ramp = np.linspace(0.0, 1.0, n, dtype=np.float32)
        mixed = out[:n] * ramp + self._tail[-n:] * (1.0 - ramp)
        if self._tail.size > n:
            self.playback.enqueue(self._tail[:-n], rate)
        self.playback.enqueue(np.concatenate([mixed, out[n:-fade]]), rate)
        self._tail = out[-fade:].copy()

    def _flush_tail(self) -> None:
        if self._tail.size:
            self.playback.enqueue(self._tail, self.converter.output_rate)
            self._tail = np.empty(0, dtype=np.float32)

    def stop(self) -> None:
        self._stopping.set()
        try:
            self._queue.put_nowait(None)
        except queue.Full:
            pass


class ConversionPipeline:
    """mic -> chunked voice converter -> virtual mic."""

    def __init__(
        self,
        config,
        converter: VoiceConverter,
        on_status: Callable[[str], None] | None = None,
        on_latency: Callable[[float], None] | None = None,
    ):
        self.config = config
        self.converter = converter
        self.on_status = on_status or (lambda _status: None)
        self.on_latency = on_latency or (lambda _seconds: None)

        self.playback: Playback | None = None
        self.capture: MicCapture | None = None
        self.worker: ConversionWorker | None = None

    def start(self) -> None:
        self.on_status(f"Loading {self.converter.name}…")
        self.converter.load()

        self.playback = Playback(
            output_device=resolve_device("output", self.config.output_device),
            monitor_device=resolve_device("output", self.config.monitor_device),
        )
        self.playback.start()
        self.worker = ConversionWorker(
            converter=self.converter,
            playback=self.playback,
            chunk_ms=self.config.vc_chunk_ms,
            context_ms=self.config.vc_context_ms,
            on_status=self.on_status,
            on_latency=self.on_latency,
        )
        self.worker.start()
        self.capture = MicCapture(
            on_block=self.worker.submit,
            device=resolve_device("input", self.config.input_device),
        )
        self.capture.start()
        self.on_status(f"Live ({self.converter.name})")

    def stop(self) -> None:
        if self.capture is not None:
            try:
                self.capture.stop()
            except Exception as exc:  # noqa: BLE001
                print(f"[conversion] capture stop: {exc}")
            self.capture = None
        if self.worker is not None:
            self.worker.stop()
            self.worker.join(timeout=10)
            self.worker = None
        if self.playback is not None:
            self.playback.stop()
            self.playback = None
        self.on_status("Idle")
