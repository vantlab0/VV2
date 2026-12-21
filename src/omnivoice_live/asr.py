from __future__ import annotations

import queue
import threading
from pathlib import Path
from typing import Callable

import numpy as np


class AsrWorker(threading.Thread):
    """Transcribes utterances with faster-whisper (CPU, int8)."""

    def __init__(
        self,
        in_queue: queue.Queue,
        out_queue: queue.Queue,
        model_size: str = "small.en",
        language: str | None = "en",
        on_text: Callable[[str], None] | None = None,
        on_error: Callable[[str], None] | None = None,
    ):
        super().__init__(name="asr", daemon=True)
        self.in_queue = in_queue
        self.out_queue = out_queue
        self.model_size = model_size
        self.language = language
        self.on_text = on_text or (lambda _text: None)
        self.on_error = on_error or (lambda _message: None)

    def run(self) -> None:
        from faster_whisper import WhisperModel

        from .model_store import local_model

        if Path(self.model_size).is_dir():
            model_id = self.model_size
        else:
            local = local_model(f"faster-whisper-{self.model_size}")
            model_id = str(local) if local is not None else self.model_size
        try:
            model = WhisperModel(model_id, device="cpu", compute_type="int8")
        except Exception as exc:  # noqa: BLE001 - surfaced in the UI
            self.on_error(f"Speech recognition could not start: {exc}")
            return
        while True:
            item = self.in_queue.get()
            if item is None:
                return
            audio, started_at = item
            try:
                segments, _info = model.transcribe(
                    np.asarray(audio, dtype=np.float32),
                    language=self.language,
                    beam_size=1,
                    vad_filter=False,
                    condition_on_previous_text=False,
                )
                text = " ".join(segment.text.strip() for segment in segments).strip()
            except Exception as exc:  # noqa: BLE001 - keep the live loop alive
                print(f"[asr] {exc}")
                continue
            if not text:
                continue
            self.on_text(text)
            self.out_queue.put((text, started_at))
