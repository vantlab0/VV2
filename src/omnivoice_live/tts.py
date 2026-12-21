from __future__ import annotations

import queue
import threading
import time
from typing import Callable, Protocol

import numpy as np


class VoiceBackend(Protocol):
    def load(self): ...
    def synthesize(self, text: str, prompt=None, instruct: str | None = None) -> np.ndarray: ...


class OmniVoiceBackend:
    """Thin wrapper around the OmniVoice model with lazy loading."""

    MODEL_ID = "k2-fsa/OmniVoice"

    def __init__(self, num_step: int = 16, speed: float = 1.0):
        self.num_step = num_step
        self.speed = speed
        self.model = None
        self.device = None

    def load(self):
        if self.model is not None:
            return self.model
        import torch
        from omnivoice import OmniVoice

        from .model_store import local_model

        if torch.cuda.is_available():
            self.device = "cuda:0"
            dtype = torch.float16
        else:
            mps = getattr(torch.backends, "mps", None)
            self.device = "mps" if mps is not None and mps.is_available() else "cpu"
            dtype = torch.float32

        model_id = self.MODEL_ID
        bundled = local_model("omnivoice")
        if bundled is not None:
            model_id = str(bundled)

        kwargs = {}
        reference_asr = local_model("whisper-large-v3-turbo")
        if reference_asr is not None:
            kwargs["asr_model_name"] = str(reference_asr)

        self.model = OmniVoice.from_pretrained(
            model_id, device_map=self.device, dtype=dtype, **kwargs
        )
        return self.model

    def encode_voice(self, wav_path: str, ref_text: str | None = None):
        """Encode a reference clip into a reusable VoiceClonePrompt."""
        model = self.load()
        return model.create_voice_clone_prompt(ref_audio=wav_path, ref_text=ref_text)

    def synthesize(
        self,
        text: str,
        prompt=None,
        instruct: str | None = None,
        normalize_text: bool = False,
    ) -> np.ndarray:
        model = self.load()
        kwargs = {"text": text, "num_step": self.num_step, "speed": self.speed}
        if prompt is not None:
            kwargs["voice_clone_prompt"] = prompt
        if instruct:
            kwargs["instruct"] = instruct
        if normalize_text:
            kwargs["normalize_text"] = True
        audio = model.generate(**kwargs)
        return audio[0]


class OmniVoiceService:
    """Shared, thread-safe front end for the single loaded OmniVoice model.

    The studio and the live-call pipeline both use this so the model is only
    loaded once and generations are serialized (the model is not re-entrant).
    """

    def __init__(self):
        self._backend = OmniVoiceBackend()
        self._load_lock = threading.Lock()
        self._generate_lock = threading.Lock()
        self._prompt_lock = threading.Lock()
        self._prompts: dict[str, object] = {}
        self.num_step = 16
        self.speed = 1.0

    def load(self):
        with self._load_lock:
            return self._backend.load()

    @property
    def device(self) -> str | None:
        return self._backend.device

    def encode_voice(self, wav_path: str, ref_text: str | None = None):
        self.load()
        with self._generate_lock:
            return self._backend.encode_voice(wav_path, ref_text)

    def prompt_for(self, profile):
        if profile is None or not profile.prompt_file:
            return None
        with self._prompt_lock:
            if profile.name not in self._prompts:
                from omnivoice import VoiceClonePrompt

                self._prompts[profile.name] = VoiceClonePrompt.load(profile.prompt_file)
            return self._prompts[profile.name]

    def forget(self, name: str) -> None:
        with self._prompt_lock:
            self._prompts.pop(name, None)

    def synthesize(
        self,
        text: str,
        prompt=None,
        instruct: str | None = None,
        num_step: int | None = None,
        speed: float | None = None,
        normalize_text: bool = False,
    ) -> np.ndarray:
        self.load()
        with self._generate_lock:
            self._backend.num_step = self.num_step if num_step is None else num_step
            self._backend.speed = self.speed if speed is None else speed
            return self._backend.synthesize(
                text,
                prompt=prompt,
                instruct=instruct,
                normalize_text=normalize_text,
            )


_service: OmniVoiceService | None = None
_service_lock = threading.Lock()


def get_service() -> OmniVoiceService:
    global _service
    with _service_lock:
        if _service is None:
            _service = OmniVoiceService()
        return _service


class GenerateWorker(threading.Thread):
    """One-off synthesis for the studio UI."""

    def __init__(
        self,
        service: OmniVoiceService,
        text: str,
        profile,
        num_step: int,
        speed: float,
        normalize_text: bool,
        on_done: Callable[[np.ndarray], None],
        on_error: Callable[[str], None],
    ):
        super().__init__(name="generate", daemon=True)
        self.service = service
        self.text = text
        self.profile = profile
        self.num_step = num_step
        self.speed = speed
        self.normalize_text = normalize_text
        self.on_done = on_done
        self.on_error = on_error

    def run(self) -> None:
        try:
            audio = self.service.synthesize(
                self.text,
                prompt=self.service.prompt_for(self.profile),
                num_step=self.num_step,
                speed=self.speed,
                normalize_text=self.normalize_text,
            )
        except Exception as exc:  # noqa: BLE001 - reported in the UI
            self.on_error(str(exc))
            return
        self.on_done(audio)


class TtsWorker(threading.Thread):
    """Synthesizes queued text and hands audio to the playback queue."""

    def __init__(
        self,
        in_queue: queue.Queue,
        playback,
        prompt_provider: Callable[[], object] | None = None,
        num_step: int = 16,
        speed: float = 1.0,
        on_latency: Callable[[float], None] | None = None,
        on_error: Callable[[str], None] | None = None,
        backend: VoiceBackend | None = None,
    ):
        super().__init__(name="tts", daemon=True)
        self.in_queue = in_queue
        self.playback = playback
        self.prompt_provider = prompt_provider or (lambda: None)
        self.on_latency = on_latency or (lambda _seconds: None)
        self.on_error = on_error or (lambda _message: None)
        self.backend = backend or OmniVoiceBackend(num_step=num_step, speed=speed)

    def run(self) -> None:
        try:
            self.backend.load()
        except Exception as exc:  # noqa: BLE001 - surfaced in the UI
            self.on_error(f"The voice engine could not start: {exc}")
            return
        try:
            self.prompt_provider()  # warm the active voice prompt
        except Exception as exc:  # noqa: BLE001
            print(f"[tts] prompt warm-up failed: {exc}")
        while True:
            item = self.in_queue.get()
            if item is None:
                return
            text, started_at = item
            try:
                audio = self.backend.synthesize(text, prompt=self.prompt_provider())
            except Exception as exc:  # noqa: BLE001 - keep the live loop alive
                print(f"[tts] {exc}")
                continue
            self.playback.enqueue(audio)
            self.on_latency(time.perf_counter() - started_at)
