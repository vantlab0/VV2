#!/usr/bin/env python3
"""One-click setup for vv2 with live installation status.

Run with the system Python (3.10+):  python installer.py
It creates .venv, installs PyTorch, OmniVoice and all libraries, then can
launch the app. Uses only the standard library (tkinter).
"""

from __future__ import annotations

import os
import queue
import shutil
import subprocess
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import messagebox

ROOT = Path(__file__).resolve().parent

# Keep model caches in the same per-user folder the app uses.
_base = os.environ.get("LOCALAPPDATA")
os.environ.setdefault(
    "HF_HOME", str((Path(_base) if _base else Path.home() / ".cache") / "vv2" / "hf")
)
os.environ.setdefault("HF_HUB_ETAG_TIMEOUT", "20")
os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "60")

# huggingface.co is blocked on some networks; fall back to the public mirror.
import socket


def _reachable(host: str, port: int = 443, timeout: float = 2.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


if not os.environ.get("HF_ENDPOINT") and not _reachable("huggingface.co"):
    os.environ["HF_ENDPOINT"] = "https://hf-mirror.com"

RED = "#D32F2F"
RED_DARK = "#B71C1C"
RED_LIGHT = "#FDECEC"
BG = "#FFFFFF"
FG = "#1F1F1F"
MUTED = "#777777"
GREEN = "#1B7F3B"

STEPS = [
    ("python", "Check Python version"),
    ("venv", "Create virtual environment"),
    ("pip", "Upgrade pip"),
    ("torch", "Install PyTorch"),
    ("project", "Install vv2 and its libraries"),
    ("model", "Download voice models"),
    ("verify", "Verify installation"),
    ("vbcable", "Install VB-Cable virtual microphone"),
]
STEP_TITLES = dict(STEPS)
ICONS = {
    "pending": ("○", MUTED),
    "running": ("◌", RED),
    "done": ("●", GREEN),
    "failed": ("✕", RED),
    "skipped": ("–", MUTED),
}


def detect_nvidia_gpu() -> str | None:
    """Best-effort NVIDIA GPU detection on Windows."""
    if os.name != "nt":
        return None
    commands = [
        ["powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_VideoController).Name"],
        ["wmic", "path", "win32_VideoController", "get", "name"],
    ]
    for command in commands:
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=30)
        except Exception:  # noqa: BLE001 - fall through to the next method
            continue
        for line in result.stdout.splitlines():
            if "nvidia" in line.lower():
                return line.strip()
    return None


class Installer:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.events: queue.Queue = queue.Queue()
        self.running = False
        self.use_gpu = False
        self.venv_python = self._venv_python()
        self.step_labels: dict[str, tk.Label] = {}
        self._progress = 0.0
        self._current_step: str | None = None

        self._build()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(100, self._drain)
        self.root.after(40, self._animate)

    # -- paths -------------------------------------------------------------
    def _venv_python(self) -> Path:
        if os.name == "nt":
            return ROOT / ".venv" / "Scripts" / "python.exe"
        return ROOT / ".venv" / "bin" / "python"

    # -- UI ----------------------------------------------------------------
    def _build(self) -> None:
        self.root.title("vv2 Setup")
        self.root.geometry("800x680")
        self.root.minsize(700, 600)
        self.root.configure(bg=BG)

        wrap = tk.Frame(self.root, bg=BG, padx=28, pady=22)
        wrap.pack(fill="both", expand=True)

        tk.Label(
            wrap, text="vv2", font=("Segoe UI", 22, "bold"),
            bg=BG, fg=FG, anchor="w",
        ).pack(fill="x")
        tk.Label(
            wrap,
            text=(
                "This installs everything the app needs: PyTorch, OmniVoice, "
                "Whisper speech recognition, audio libraries and the UI toolkit."
            ),
            font=("Segoe UI", 10), bg=BG, fg=MUTED, anchor="w",
            justify="left", wraplength=720,
        ).pack(fill="x", pady=(2, 16))

        steps_frame = tk.Frame(
            wrap, bg=BG, highlightbackground="#EEEEEE", highlightthickness=1,
            padx=16, pady=12,
        )
        steps_frame.pack(fill="x")
        for key, title in STEPS:
            label = tk.Label(
                steps_frame, text=f"○  {title}", font=("Segoe UI", 10),
                bg=BG, fg=MUTED, anchor="w",
            )
            label.pack(fill="x", pady=2)
            self.step_labels[key] = label

        self.progress = tk.Canvas(wrap, height=6, bg="#F6E3E3", highlightthickness=0)
        self.progress.pack(fill="x", pady=(14, 12))
        self.progress_bar = self.progress.create_rectangle(0, 0, 0, 6, fill=RED, outline="")

        self.gpu_label = tk.Label(
            wrap,
            text="Your graphics card is detected automatically when installation starts.",
            font=("Segoe UI", 9),
            bg=BG,
            fg=MUTED,
            anchor="w",
        )
        self.gpu_label.pack(fill="x")

        self.launch_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            wrap,
            text="Open vv2 when installation finishes",
            variable=self.launch_var,
            bg=BG,
            fg=FG,
            activebackground=BG,
            selectcolor=BG,
            font=("Segoe UI", 9),
            anchor="w",
        ).pack(fill="x")

        self.vbcable_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            wrap,
            text="Install VB-Cable virtual microphone (asks for admin permission)",
            variable=self.vbcable_var,
            bg=BG,
            fg=FG,
            activebackground=BG,
            selectcolor=BG,
            font=("Segoe UI", 9),
            anchor="w",
        ).pack(fill="x")

        self.show_details = tk.BooleanVar(value=False)
        tk.Checkbutton(
            wrap,
            text="Show installation details",
            variable=self.show_details,
            command=self._toggle_details,
            bg=BG,
            fg=MUTED,
            activebackground=BG,
            selectcolor=BG,
            font=("Segoe UI", 9),
            anchor="w",
        ).pack(fill="x")

        self.log_frame = tk.Frame(wrap, bg=BG)
        log_frame = self.log_frame
        self.log = tk.Text(
            log_frame, height=12, bg="#FAFAFA", fg=FG, relief="flat",
            highlightbackground="#EEEEEE", highlightthickness=1,
            font=("Consolas", 9), padx=8, pady=6, state="disabled", wrap="word",
        )
        scrollbar = tk.Scrollbar(log_frame, command=self.log.yview)
        self.log.configure(yscrollcommand=scrollbar.set)
        self.log.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        buttons = tk.Frame(wrap, bg=BG)
        buttons.pack(fill="x")
        self.buttons_frame = buttons
        self.install_btn = tk.Button(
            buttons, text="Install everything", command=self._start,
            bg=RED, fg="white", activebackground=RED_DARK, activeforeground="white",
            relief="flat", font=("Segoe UI", 10, "bold"), padx=18, pady=8,
            cursor="hand2",
        )
        self.install_btn.pack(side="left")
        self.launch_btn = tk.Button(
            buttons, text="Launch app", command=self._launch,
            bg=BG, fg=RED, activebackground=RED_LIGHT, activeforeground=RED,
            relief="flat", highlightbackground=RED, highlightthickness=1,
            font=("Segoe UI", 10, "bold"), padx=18, pady=8, state="disabled",
            cursor="hand2",
        )
        self.launch_btn.pack(side="left", padx=(8, 0))
        tk.Button(
            buttons, text="VB-Cable download",
            command=lambda: webbrowser.open("https://vb-audio.com/Cable/"),
            bg=BG, fg=MUTED, activebackground="#F5F5F5", relief="flat",
            highlightbackground="#DDDDDD", highlightthickness=1,
            font=("Segoe UI", 9), padx=12, pady=8, cursor="hand2",
        ).pack(side="right")

    # -- animation ---------------------------------------------------------
    def _toggle_details(self) -> None:
        if self.show_details.get():
            self.log_frame.pack(
                fill="both", expand=True, pady=(10, 10), before=self.buttons_frame
            )
        else:
            self.log_frame.pack_forget()

    def _animate(self) -> None:
        width = max(self.progress.winfo_width(), 1)
        if self.running:
            self._progress = (self._progress + 0.015) % 1.0
            bar = width * 0.28
            x = (width + bar) * self._progress - bar
            self.progress.coords(self.progress_bar, x, 0, x + bar, 6)
        else:
            self.progress.coords(self.progress_bar, 0, 0, width, 6)
        self.root.after(40, self._animate)

    # -- event plumbing ----------------------------------------------------
    def _event(self, *event) -> None:
        self.events.put(event)

    def _drain(self) -> None:
        try:
            while True:
                event = self.events.get_nowait()
                kind = event[0]
                if kind == "step":
                    self._render_step(event[1], event[2])
                elif kind == "log":
                    self._append_log(event[1])
                elif kind == "finished":
                    self._finished(bool(event[1]))
        except queue.Empty:
            pass
        self.root.after(100, self._drain)

    def _render_step(self, key: str, status: str) -> None:
        icon, color = ICONS[status]
        self.step_labels[key].configure(text=f"{icon}  {STEP_TITLES[key]}", fg=color)

    def _append_log(self, text: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", text)
        self.log.see("end")
        self.log.configure(state="disabled")

    # -- installation ------------------------------------------------------
    def _start(self) -> None:
        if self.running:
            return
        free = shutil.disk_usage(ROOT).free
        if free < 8 * 1024**3 and not messagebox.askyesno(
            "Low disk space",
            f"Only {free / 1024**3:.1f} GB free. The installation needs about "
            "8 GB. Continue anyway?",
        ):
            return
        self.running = True
        gpu = detect_nvidia_gpu()
        self.use_gpu = gpu is not None
        self.install_vbcable = self.vbcable_var.get()
        self.gpu_label.configure(
            text=(
                f"GPU detected: {gpu} → installing the CUDA build"
                if gpu
                else "No NVIDIA GPU detected → installing the CPU build"
            )
        )
        self.install_btn.configure(state="disabled", text="Installing…")
        self.launch_btn.configure(state="disabled")
        for key, _title in STEPS:
            self._render_step(key, "pending")
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        try:
            self._event("step", "python", "running")
            if sys.version_info < (3, 10):
                raise RuntimeError(
                    "Python 3.10 or newer is required. Install it from python.org "
                    "and run installer.py again."
                )
            self._event("log", f"Using Python {sys.version.split()[0]} ({sys.executable})\n")
            self._event("step", "python", "done")

            self._event("step", "venv", "running")
            self._current_step = "venv"
            if not self.venv_python.exists():
                self._run_cmd([sys.executable, "-m", "venv", str(ROOT / ".venv")])
            self._event("step", "venv", "done")
            self._current_step = None

            self._pip("pip", ["install", "--upgrade", "pip"])

            torch_args = ["install", "torch", "torchaudio"]
            if self.use_gpu:
                torch_args += ["--index-url", "https://download.pytorch.org/whl/cu128"]
            else:
                torch_args += ["--index-url", "https://download.pytorch.org/whl/cpu"]
            self._pip("torch", torch_args)

            self._pip("project", ["install", "-e", str(ROOT)])

            self._event("step", "model", "running")
            self._event(
                "log",
                "\nModel download endpoint: "
                f"{os.environ.get('HF_ENDPOINT', 'https://huggingface.co')}\n",
            )
            try:
                self._run_cmd(
                    [str(self.venv_python), "-m", "omnivoice_live.model_store"]
                )
                self._event("step", "model", "done")
            except Exception as exc:  # noqa: BLE001 - downloaded on first use instead
                self._event("log", f"\nModel download skipped ({exc}). ")
                self._event("log", "It will download automatically the first time the app speaks.\n")
                self._event("step", "model", "skipped")

            self._event("step", "verify", "running")
            self._run_cmd(
                [
                    str(self.venv_python),
                    "-c",
                    "import omnivoice, faster_whisper, sounddevice, soundfile, "
                    "soxr, webrtcvad, PySide6; print('All modules import correctly.')",
                ]
            )
            self._run_cmd(
                [
                    str(self.venv_python),
                    "-c",
                    "import sounddevice as sd; names = [d['name'] for d in "
                    "sd.query_devices()]; cables = [n for n in names if 'cable' in "
                    "n.lower()]; print('VB-Cable detected:', cables or 'no - install it "
                    "from vb-audio.com for the virtual microphone')",
                ]
            )
            self._event("step", "verify", "done")

            if os.name == "nt" and self.install_vbcable:
                self._event("step", "vbcable", "running")
                try:
                    self._run_cmd(
                        [
                            str(self.venv_python),
                            "-c",
                            "from omnivoice_live.vbcable import install_vbcable; "
                            "install_vbcable(lambda s: print(s, flush=True))",
                        ]
                    )
                    self._event("step", "vbcable", "done")
                    self._event(
                        "log",
                        "\nVB-Cable: accept the Windows administrator prompt if it is "
                        "still open, then restart your computer.\n",
                    )
                except Exception as exc:  # noqa: BLE001 - optional step
                    self._event("log", f"\nVB-Cable was not installed: {exc}\n")
                    self._event("step", "vbcable", "skipped")
            else:
                self._event("step", "vbcable", "skipped")

            self._event("finished", True)
        except Exception as exc:  # noqa: BLE001 - shown in the UI
            if self._current_step:
                self._event("step", self._current_step, "failed")
                self._current_step = None
            self._event("log", f"\nERROR: {exc}\n")
            self._event("finished", False)

    def _pip(self, step: str, args: list[str]) -> None:
        self._current_step = step
        self._event("step", step, "running")
        self._run_cmd([str(self.venv_python), "-m", "pip", *args])
        self._event("step", step, "done")
        self._current_step = None

    def _run_cmd(self, command: list[str]) -> None:
        self._event("log", f"\n> {' '.join(command)}\n")
        process = subprocess.Popen(
            command,
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            bufsize=1,
            env={**os.environ, "PYTHONUNBUFFERED": "1"},
        )
        assert process.stdout is not None
        for line in process.stdout:
            self._event("log", line)
        code = process.wait()
        if code != 0:
            raise RuntimeError(f"Command failed with exit code {code}: {' '.join(command)}")

    def _finished(self, success: bool) -> None:
        self.running = False
        self.install_btn.configure(state="normal", text="Re-run installation")
        if success:
            self.launch_btn.configure(state="normal")
            self._append_log("\nInstallation finished. Click “Launch app”.\n")
            if self.launch_var.get():
                self.root.after(1200, self._launch)
        else:
            self.show_details.set(True)
            self._toggle_details()
            self._append_log("\nInstallation failed. Fix the error above and try again.\n")

    def _launch(self) -> None:
        if not self.venv_python.exists():
            return
        subprocess.Popen([str(self.venv_python), "-m", "omnivoice_live"], cwd=ROOT)

    def _on_close(self) -> None:
        if self.running and not messagebox.askyesno(
            "Installation running", "Quit while the installation is running?"
        ):
            return
        self.root.destroy()


def main() -> int:
    root = tk.Tk()
    Installer(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
