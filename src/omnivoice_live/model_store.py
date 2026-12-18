from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Callable

# Folder name -> Hugging Face repository.
MODEL_REPOS = {
    "omnivoice": "k2-fsa/OmniVoice",
    "faster-whisper-small.en": "Systran/faster-whisper-small.en",
    "whisper-large-v3-turbo": "openai/whisper-large-v3-turbo",
}

ESSENTIAL_MODELS = ("omnivoice", "faster-whisper-small.en")
REFERENCE_ASR_MODEL = "whisper-large-v3-turbo"


def models_dir() -> Path:
    """Where voice models are stored.

    ``VV2_MODELS_DIR`` overrides it (used when preparing the installer),
    otherwise it is a writable per-user folder.
    """
    override = os.environ.get("VV2_MODELS_DIR")
    if override:
        return Path(override)
    base = os.environ.get("LOCALAPPDATA")
    root = Path(base) if base else Path.home() / ".cache"
    return root / "vv2" / "models"


def local_model(name: str) -> Path | None:
    """Path to an already-downloaded model folder, or None."""
    path = models_dir() / name
    if path.is_dir() and any(path.iterdir()):
        return path
    return None


def download(name: str, on_status: Callable[[str], None] | None = None) -> Path:
    """Download one model as a plain folder (no Hugging Face cache layout)."""
    from huggingface_hub import snapshot_download

    status = on_status or (lambda _message: None)
    target = models_dir() / name
    if local_model(name) is not None:
        return target

    target.mkdir(parents=True, exist_ok=True)
    status(f"Downloading {name}…")
    snapshot_download(MODEL_REPOS[name], local_dir=str(target))
    # Metadata folder created by huggingface_hub; not needed at runtime.
    shutil.rmtree(target / ".cache", ignore_errors=True)
    status(f"{name} ready")
    return target


def download_all(
    on_status: Callable[[str], None] | None = None,
    include_reference_asr: bool = False,
) -> None:
    names = list(ESSENTIAL_MODELS)
    if include_reference_asr:
        names.append(REFERENCE_ASR_MODEL)
    for name in names:
        download(name, on_status)


if __name__ == "__main__":
    download_all(print)
