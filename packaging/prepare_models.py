#!/usr/bin/env python3
"""Download the voice model weights that the Windows installer can bundle.

The models land in ``packaging/models/hf/hub`` using the Hugging Face cache
layout. ``packaging/installer.iss`` copies that tree to ``%LOCALAPPDATA%/vv2/hf``
during installation, and the app points ``HF_HOME`` there, so the app starts
fully offline.

Usage:
    python packaging/prepare_models.py
    python packaging/prepare_models.py --skip-reference-asr   # smaller
"""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODELS_DIR = ROOT / "models" / "hf"

# OmniVoice TTS + the live speech-recognition model (default small.en).
BASE_MODELS = ("k2-fsa/OmniVoice", "Systran/faster-whisper-small.en")
# Used to auto-transcribe reference audio when no transcript is supplied.
REFERENCE_ASR = "openai/whisper-large-v3-turbo"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--skip-reference-asr",
        action="store_true",
        help="do not bundle the Whisper model used to auto-transcribe reference audio",
    )
    args = parser.parse_args()

    from huggingface_hub import snapshot_download

    repos = list(BASE_MODELS)
    if not args.skip_reference_asr:
        repos.append(REFERENCE_ASR)

    cache_dir = MODELS_DIR / "hub"
    cache_dir.mkdir(parents=True, exist_ok=True)
    for repo in repos:
        print(f"Downloading {repo} ...", flush=True)
        snapshot_download(repo, cache_dir=str(cache_dir))

    _materialize_symlinks(MODELS_DIR)
    total = sum(path.stat().st_size for path in MODELS_DIR.rglob("*") if path.is_file())
    print(f"Bundled models: {total / 1024**3:.2f} GiB in {MODELS_DIR}")
    return 0


def _materialize_symlinks(root: Path) -> None:
    """Windows runners may create symlinks in the cache; store real files."""
    for path in sorted(root.rglob("*")):
        if not path.is_symlink():
            continue
        target = path.resolve()
        path.unlink()
        if target.is_dir():
            shutil.copytree(target, path)
        else:
            shutil.copy2(target, path)


if __name__ == "__main__":
    raise SystemExit(main())
