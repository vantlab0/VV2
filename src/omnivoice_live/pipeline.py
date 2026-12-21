from __future__ import annotations

import queue
import threading
import time
from typing import Callable

import numpy as np

from .asr import AsrWorker
from .audio_io import MicCapture, Playback, resolve_device
from .config import AppConfig
from .tts import TtsWorker, get_service
from .vad import UtteranceSegmenter
from .voices import VoiceStore


class LivePipeline:
    """mic -> VAD -> ASR -> TTS -> virtual mic, all on worker threads."""

    def __init__(
        self,
        config: AppConfig,
        voices: VoiceStore,
        service=None,
        on_transcript: Callable[[str], None] | None = None,
        on_status: Callable[[str], None] | None = None,
        on_latency: Callable[[float], None] | None = None,
    ):
        self.config = config
        self.voices = voices
        self.service = service or get_service()
        self.on_transcript = on_transcript or (lambda _text: None)
        self.on_status = on_status or (lambda _status: None)
        self.on_latency = on_latency or (lambda _seconds: None)

        self._running = False
        self._asr_in: queue.Queue | None = None
        self._tts_in: queue.Queue | None = None

        self.playback: Playback | None = None
        self.capture: MicCapture | None = None
        self.segmenter: UtteranceSegmenter | None = None
        self.asr: AsrWorker | None = None
        self.tts: TtsWorker | None = None

    # -- lifecycle ---------------------------------------------------------
    def start(self) -> None:
        self.on_status("Starting audio…")
        self._running = True
        try:
            self.playback = Playback(
                output_device=resolve_device("output", self.config.output_device),
                monitor_device=resolve_device("output", self.config.monitor_device),
            )
            self.playback.start()

            self._asr_in = queue.Queue()
            self._tts_in = queue.Queue()
            self.service.num_step = self.config.tts_num_step
            self.service.speed = self.config.tts_speed

            self.segmenter = UtteranceSegmenter(
                aggressiveness=self.config.vad_aggressiveness,
                silence_ms=self.config.vad_silence_ms,
                min_speech_ms=self.config.vad_min_speech_ms,
                max_utterance_s=self.config.max_utterance_s,
            )
            self.asr = AsrWorker(
                self._asr_in,
                self._tts_in,
                model_size=self.config.asr_model,
                language=self.config.asr_language,
                on_text=self.on_transcript,
                on_error=self._report_error,
            )
            self.tts = TtsWorker(
                self._tts_in,
                self.playback,
                prompt_provider=self._active_prompt,
                num_step=self.config.tts_num_step,
                speed=self.config.tts_speed,
                on_latency=self.on_latency,
                on_error=self._report_error,
                backend=self.service,
            )
            self.capture = MicCapture(
                on_block=self._on_block,
                device=resolve_device("input", self.config.input_device),
            )

            self.asr.start()
            self.tts.start()
            self.capture.start()
        except Exception:
            self.stop()
            raise
        self.on_status("Live")

    def _report_error(self, message: str) -> None:
        self.on_status(f"Error: {message}")

    def _active_prompt(self):
        return self.service.prompt_for(self.voices.active_profile())

    def _on_block(self, block: np.ndarray) -> None:
        if not self._running or self.segmenter is None or self._asr_in is None:
            return
        # Half-duplex gate: never transcribe our own synthesized voice.
        if (
            self.config.mute_while_speaking
            and self.playback is not None
            and self.playback.is_playing()
        ):
            return
        for utterance in self.segmenter.push(block):
            self._asr_in.put((utterance, time.perf_counter()))

    def stop(self) -> None:
        if not self._running:
            return
        self._running = False
        self.on_status("Stopping…")

        if self.capture is not None:
            try:
                self.capture.stop()
            except Exception as exc:  # noqa: BLE001
                print(f"[pipeline] capture stop: {exc}")
            self.capture = None

        # Drop anything still queued, then tell the workers to exit.
        for work_queue in (self._asr_in, self._tts_in):
            if work_queue is not None:
                while not work_queue.empty():
                    try:
                        work_queue.get_nowait()
                    except queue.Empty:
                        break
                work_queue.put(None)

        if self.asr is not None:
            self.asr.join(timeout=2)
            self.asr = None
        if self.tts is not None:
            self.tts.join(timeout=2)
            self.tts = None
        if self.playback is not None:
            self.playback.stop()
            self.playback = None

        self._asr_in = None
        self._tts_in = None
        self.segmenter = None
        self.on_status("Idle")
