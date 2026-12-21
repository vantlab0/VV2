"""Write src/omnivoice_live/_build.py with the build number used by OTA updates."""

from __future__ import annotations

import argparse
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TARGET = ROOT.parent / "src" / "omnivoice_live" / "_build.py"


def git_build_number() -> int:
    try:
        result = subprocess.run(
            ["git", "rev-list", "--count", "HEAD"],
            cwd=ROOT.parent,
            capture_output=True,
            text=True,
            timeout=30,
        )
        return int(result.stdout.strip() or 0) if result.returncode == 0 else 0
    except Exception:  # noqa: BLE001 - not a git checkout
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--number", type=int, help="build number (default: git commit count)")
    args = parser.parse_args()

    number = args.number if args.number is not None else git_build_number()
    TARGET.write_text(
        "# Generated at build time. Do not commit.\n"
        f"BUILD_NUMBER = {int(number)}\n",
        encoding="utf-8",
    )
    print(f"Build number {number} -> {TARGET}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
