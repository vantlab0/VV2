from __future__ import annotations

from collections import deque

import numpy as np
import webrtcvad


class UtteranceSegmenter:
    """Turns a continuous mic stream into speech utterances using WebRTC VAD."""

    def __init__(
        self,
        samplerate: int = 16000,
        frame_ms: int = 30,
        aggressiveness: int = 2,
        silence_ms: int = 450,
        min_speech_ms: int = 200,
        max_utterance_s: float = 12.0,
        preroll_ms: int = 300,
    ):
        if samplerate not in (8000, 16000, 32000, 48000):
            raise ValueError("samplerate must be 8000, 16000, 32000 or 48000")
        if frame_ms not in (10, 20, 30):
            raise ValueError("frame_ms must be 10, 20 or 30")

        self.samplerate = samplerate
        self.frame_samples = samplerate * frame_ms // 1000
        self.vad = webrtcvad.Vad(aggressiveness)

        self._silence_frames = max(1, silence_ms // frame_ms)
        self._min_speech_frames = max(1, min_speech_ms // frame_ms)
        self._max_frames = max(1, int(max_utterance_s * 1000 / frame_ms))

        self._preroll: deque = deque(maxlen=max(1, preroll_ms // frame_ms))
        self._pending = np.empty(0, dtype=np.int16)
        self._active: list[np.ndarray] | None = None
        self._speech_frames = 0
        self._silence_run = 0
        self._frames = 0

    def push(self, block: np.ndarray) -> list[np.ndarray]:
        """Feed float32 mono samples; returns completed utterances (float32)."""
        pcm = np.clip(np.asarray(block, dtype=np.float32), -1.0, 1.0)
        pcm16 = (pcm * 32767.0).astype(np.int16)
        self._pending = np.concatenate([self._pending, pcm16])

        done: list[np.ndarray] = []
        while self._pending.size >= self.frame_samples:
            frame = self._pending[: self.frame_samples]
            self._pending = self._pending[self.frame_samples :]
            is_speech = self.vad.is_speech(frame.tobytes(), self.samplerate)
            utterance = self._consume(frame, is_speech)
            if utterance is not None:
                done.append(utterance)
        return done

    def _consume(self, frame: np.ndarray, is_speech: bool) -> np.ndarray | None:
        if self._active is None:
            self._preroll.append(frame)
            if not is_speech:
                return None
            self._active = list(self._preroll)
            self._preroll.clear()
            self._speech_frames = 1
            self._silence_run = 0
            self._frames = 1
            return None

        self._active.append(frame)
        self._frames += 1
        if is_speech:
            self._speech_frames += 1
            self._silence_run = 0
        else:
            self._silence_run += 1

        finished = (
            self._silence_run >= self._silence_frames
            and self._speech_frames >= self._min_speech_frames
        ) or self._frames >= self._max_frames
        if not finished:
            return None

        audio = np.concatenate(self._active).astype(np.float32) / 32768.0
        had_speech = self._speech_frames >= self._min_speech_frames
        self._active = None
        return audio if had_speech else None

    def flush(self) -> np.ndarray | None:
        """Emit any in-progress utterance (call when stopping)."""
        if self._active is None:
            return None
        audio = np.concatenate(self._active).astype(np.float32) / 32768.0
        had_speech = self._speech_frames >= self._min_speech_frames
        self._active = None
        return audio if had_speech else None
