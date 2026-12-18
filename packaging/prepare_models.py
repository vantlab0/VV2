#!/usr/bin/env python3
"""Download the voice models that the Windows installer bundles.

They are stored as plain folders under ``packaging/models`` (no Hugging Face
cache duplication). ``packaging/installer.iss`` copies them to
``%LOCALAPPDATA%/vv2/models``, and the app loads them from there by local path.

Usage:
    python packaging/prepare_models.py
    python packaging/prepare_models.py --skip-reference-asr   # smaller
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "src"))
os.environ["VV2_MODELS_DIR"] = str(ROOT / "models")

from omnivoice_live.model_store import (  # noqa: E402
    ESSENTIAL_MODELS,
    MODEL_REPOS,
    REFERENCE_ASR_MODEL,
    download,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--skip-reference-asr",
        action="store_true",
        help="do not bundle the Whisper model used to auto-transcribe reference audio",
    )
    args = parser.parse_args()

    names = list(ESSENTIAL_MODELS)
    if not args.skip_reference_asr:
        names.append(REFERENCE_ASR_MODEL)

    for name in names:
        print(f"Downloading {MODEL_REPOS[name]} ...", flush=True)
        download(name, on_status=lambda message: print(message, flush=True))

    total = sum(
        path.stat().st_size for path in (ROOT / "models").rglob("*") if path.is_file()
    )
    print(f"Bundled models: {total / 1024**3:.2f} GiB in {ROOT / 'models'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
