from __future__ import annotations

import ctypes
import os
import re
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable

VB_CABLE_PAGE = "https://vb-audio.com/Cable/"
VB_CABLE_URLS = (
    "https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack46.zip",
    "https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack43.zip",
)


def is_installed() -> bool:
    """True if a VB-Cable device is visible to sounddevice."""
    try:
        import sounddevice as sd

        return any("cable" in device["name"].lower() for device in sd.query_devices())
    except Exception:  # noqa: BLE001 - no audio stack / no driver
        return False


def install_vbcable(
    on_status: Callable[[str], None] = lambda _status: None,
    on_progress: Callable[[float], None] = lambda _progress: None,
) -> None:
    """Download and run the official VB-Cable installer elevated.

    The user only has to accept the Windows administrator prompt; the driver
    installs silently. A reboot is required before the device appears.
    """
    if os.name != "nt":
        raise RuntimeError(
            "VB-Cable can only be installed automatically on Windows. "
            f"Download it from {VB_CABLE_PAGE}"
        )
    if is_installed():
        on_status("VB-Cable is already installed.")
        return

    workdir = Path(tempfile.mkdtemp(prefix="vbcable_"))
    archive = workdir / "vbcable.zip"
    urls: list[str] = []
    latest = _latest_download_url()
    if latest:
        urls.append(latest)
    urls += [url for url in VB_CABLE_URLS if url not in urls]
    errors: list[str] = []
    for url in urls:
        try:
            on_status("Downloading the official VB-Cable driver…")
            _download(url, archive, on_progress)
            break
        except Exception as exc:  # noqa: BLE001 - try the next mirror
            errors.append(str(exc))
    else:
        raise RuntimeError(
            "Could not download VB-Cable ("
            + "; ".join(errors)
            + f"). Download it manually from {VB_CABLE_PAGE}."
        )

    on_status("Extracting the driver…")
    with zipfile.ZipFile(archive) as bundle:
        bundle.extractall(workdir)

    setup = next(workdir.rglob("VBCABLE_Setup_x64.exe"), None)
    if setup is None:
        setup = next(workdir.rglob("VBCABLE_Setup.exe"), None)
    if setup is None:
        raise RuntimeError(
            f"The VB-Cable installer was not found in the download. Get it from {VB_CABLE_PAGE}."
        )

    on_status("Waiting for the administrator prompt…")
    # -i install, -h hidden: the driver installs silently after UAC approval.
    result = ctypes.windll.shell32.ShellExecuteW(
        None, "runas", str(setup), "-i -h", str(setup.parent), 1
    )
    if result <= 32:
        raise RuntimeError(
            "Windows did not start the VB-Cable installer. "
            "The administrator prompt may have been declined."
        )
    on_status(
        "VB-Cable is installing. Restart your computer, then the virtual "
        "microphone will be available."
    )


def _latest_download_url() -> str | None:
    """Scrape the current driver package link from the official page."""
    try:
        request = urllib.request.Request(
            VB_CABLE_PAGE, headers={"User-Agent": "vv2/0.1"}
        )
        with urllib.request.urlopen(request, timeout=20) as response:
            page = response.read().decode("latin-1", "ignore")
    except Exception:  # noqa: BLE001 - fall back to the pinned URLs
        return None
    matches = re.findall(
        r"https://download\.vb-audio\.com/Download_CABLE/VBCABLE_Driver_Pack\d+\.zip",
        page,
    )
    return matches[0] if matches else None


def _download(
    url: str, destination: Path, on_progress: Callable[[float], None]
) -> None:
    request = urllib.request.Request(
        url, headers={"User-Agent": "vv2/0.1"}
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        total = int(response.headers.get("Content-Length") or 0)
        received = 0
        with destination.open("wb") as handle:
            while True:
                chunk = response.read(64 * 1024)
                if not chunk:
                    break
                handle.write(chunk)
                received += len(chunk)
                if total:
                    on_progress(min(1.0, received / total))
