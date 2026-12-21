from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import BUILD_NUMBER, __version__

REPO = "vantlab0/VV2"
INSTALLER_NAME = "vv2-Setup.exe"
USER_AGENT = "vv2-updater/0.1"

# The VPS mirror is checked first (fast where GitHub is slow); the GitHub
# release is the fallback. Both expose version.json next to the installer.
UPDATE_SOURCES = (
    "https://mingbai.vantlabltd.com/download/omnivoice/offline",
    f"https://github.com/{REPO}/releases/latest/download",
)


@dataclass(frozen=True)
class UpdateInfo:
    version: str
    build: int
    sha256: str
    installer_url: str
    source: str
    notes: str = ""


def current_build() -> int:
    return int(BUILD_NUMBER)


def version_tuple(version: str) -> tuple[int, ...]:
    parts = []
    for piece in version.split("."):
        digits = "".join(ch for ch in piece if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def is_newer(version: str, build: int) -> bool:
    remote = version_tuple(version)
    local = version_tuple(__version__)
    if remote != local:
        return remote > local
    return int(build) > current_build()


def _fetch(url: str, timeout: float) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def _parse_version_json(data: dict, source: str) -> UpdateInfo:
    version = str(data["version"])
    build = int(data.get("build", 0))
    sha256 = str(data["sha256"])
    if not sha256:
        raise ValueError("missing sha256")
    return UpdateInfo(
        version=version,
        build=build,
        sha256=sha256,
        installer_url=f"{source}/{INSTALLER_NAME}",
        source=source,
        notes=str(data.get("notes", "")),
    )


def check_for_update(timeout: float = 15.0) -> UpdateInfo | None:
    """Return the newest available update, or None if already up to date."""
    candidates: list[UpdateInfo] = []
    errors: list[str] = []
    for source in UPDATE_SOURCES:
        try:
            raw = _fetch(f"{source}/version.json", timeout)
            candidates.append(_parse_version_json(json.loads(raw.decode("utf-8")), source))
        except Exception as exc:  # noqa: BLE001 - try the next source
            errors.append(f"{source}: {exc}")
    if not candidates:
        raise RuntimeError("Could not reach the update server.\n" + "\n".join(errors))

    best = max(candidates, key=lambda info: (version_tuple(info.version), info.build))
    return best if is_newer(best.version, best.build) else None


def updates_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    root = Path(base) if base else Path.home() / ".cache"
    return root / "vv2" / "updates"


def download_update(
    info: UpdateInfo,
    on_progress: Callable[[int, int], None] | None = None,
) -> Path:
    """Download the installer and verify its checksum. Returns the file path."""
    progress = on_progress or (lambda _done, _total: None)
    destination = updates_dir() / INSTALLER_NAME
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp = destination.with_suffix(".part")

    request = urllib.request.Request(
        info.installer_url, headers={"User-Agent": USER_AGENT}
    )
    digest = hashlib.sha256()
    with urllib.request.urlopen(request, timeout=60) as response, temp.open("wb") as handle:
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = response.read(256 * 1024)
            if not chunk:
                break
            handle.write(chunk)
            digest.update(chunk)
            done += len(chunk)
            progress(done, total)

    if digest.hexdigest().lower() != info.sha256.lower():
        temp.unlink(missing_ok=True)
        raise RuntimeError("The downloaded update is corrupt (checksum mismatch).")

    os.replace(temp, destination)
    return destination


def launch_update(installer: Path) -> None:
    """Run the installer silently; it relaunches vv2 because of /LAUNCHAFTER."""
    if not getattr(sys, "frozen", False):
        raise RuntimeError("Updates can only be installed by the packaged app.")
    subprocess.Popen(
        [str(installer), "/SILENT", "/CLOSEAPPLICATIONS", "/LAUNCHAFTER"],
        close_fds=True,
    )
