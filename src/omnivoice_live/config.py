from __future__ import annotations

import json
import os
import socket
from dataclasses import asdict, dataclass, fields
from pathlib import Path

APP_NAME = "vv2"


def app_data_dir() -> Path:
    """Per-user directory for config, voices and logs."""
    base = os.environ.get("APPDATA")
    root = Path(base) if base else Path.home() / ".config"
    path = root / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def hf_home() -> Path:
    """Writable per-user Hugging Face cache (seeded by the installer)."""
    base = os.environ.get("LOCALAPPDATA")
    root = Path(base) if base else Path.home() / ".cache"
    return root / APP_NAME / "hf"


def configure_hf_home(endpoint: str = "") -> None:
    """Point model downloads at a writable folder outside Program Files.

    Must run before ``huggingface_hub`` is imported. The Windows installer puts
    the bundled voice models in this folder, so the app starts offline.
    """
    os.environ.setdefault("HF_HOME", str(hf_home()))
    os.environ.setdefault("HF_HUB_ETAG_TIMEOUT", "20")
    os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "60")
    chosen = resolve_hf_endpoint(endpoint)
    if chosen:
        os.environ.setdefault("HF_ENDPOINT", chosen)


def _host_reachable(host: str, port: int = 443, timeout: float = 2.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def resolve_hf_endpoint(configured: str = "") -> str | None:
    """Choose a Hugging Face endpoint.

    Uses the configured mirror if set, otherwise falls back to hf-mirror.com
    when huggingface.co is unreachable (common on restrictive networks).
    """
    existing = os.environ.get("HF_ENDPOINT")
    if existing:
        return existing
    if configured:
        return configured.strip().rstrip("/")
    if not _host_reachable("huggingface.co"):
        return "https://hf-mirror.com"
    return None


@dataclass
class AppConfig:
    # Device name hints; resolved against sounddevice devices at runtime.
    input_device: str | None = None
    output_device: str | None = "CABLE Input"
    monitor_device: str | None = None

    asr_model: str = "small.en"
    asr_language: str | None = "en"

    tts_num_step: int = 16
    tts_speed: float = 1.0
    normalize_text: bool = False
    hf_endpoint: str = ""

    # Voice conversion (Seed-VC / RVC)
    engine: str = "omnivoice"  # omnivoice | seedvc | rvc
    vc_reference_voice: str | None = None
    seedvc_repo: str = ""
    vc_diffusion_steps: int = 8
    vc_pitch_shift: int = 0
    vc_chunk_ms: int = 800
    vc_context_ms: int = 120
    rvc_model_path: str = ""
    rvc_index_path: str = ""
    rvc_f0_method: str = "rmvpe"
    rvc_index_rate: int = 50
    rvc_pitch_shift: int = 0

    vad_aggressiveness: int = 2
    vad_silence_ms: int = 450
    vad_min_speech_ms: int = 200
    max_utterance_s: float = 12.0

    # Drop microphone input while the synthesized voice is playing. Prevents
    # the app from transcribing itself, at the cost of missing speech that
    # overlaps the tail of an utterance. Harmless to disable with headphones.
    mute_while_speaking: bool = True

    consent_accepted: bool = False
    welcome_done: bool = False

    @classmethod
    def load(cls) -> "AppConfig":
        path = app_data_dir() / "config.json"
        if not path.exists():
            return cls()
        try:
            raw = json.loads(path.read_text("utf-8"))
        except (OSError, json.JSONDecodeError):
            return cls()
        known = {field.name for field in fields(cls)}
        return cls(**{key: value for key, value in raw.items() if key in known})

    def save(self) -> None:
        path = app_data_dir() / "config.json"
        path.write_text(json.dumps(asdict(self), indent=2), "utf-8")
