<p align="center">
  <img src="docs/logo.svg" width="96" alt="vv2 logo">
</p>

<h1 align="center">vv2</h1>

<p align="center">
  Voice cloning studio and live-call microphone for Windows.
</p>

<p align="center">
  <a href="https://github.com/vantlab0/VV2/actions/workflows/build-windows.yml"><img src="https://github.com/vantlab0/VV2/actions/workflows/build-windows.yml/badge.svg" alt="Build"></a>
  <img src="https://img.shields.io/badge/platform-Windows%2010%2F11-0078D6" alt="Platform">
  <img src="https://img.shields.io/badge/python-3.10%2B-3776AB" alt="Python">
  <img src="https://img.shields.io/badge/license-Apache--2.0-D32F2F" alt="License">
</p>

---

## Overview

vv2 records or imports a short voice sample, clones it, and speaks your text in
that voice. On calls it works as a virtual microphone: you speak, vv2
transcribes you and the other side hears the cloned voice through the virtual
audio cable.

It runs entirely on your computer. The only network traffic is the one-time
model download and optional updates.

- **Voice Studio** – import any audio file or record a sample, manage a voice
  library, synthesize speech, preview and export WAV.
- **Live Call** – route the generated voice into WhatsApp, Discord, Zoom or any
  app that accepts a microphone.
- **Voice engines** – OmniVoice text-to-speech by default, plus optional
  Seed-VC and RVC voice-conversion backends.
- **Self-contained** – the installer sets up Python, PyTorch, the models and
  the VB-Cable virtual microphone (with one Windows admin prompt).

## Download

**[Download vv2 for Windows](https://mingbai.vantlabltd.com/download/omnivoice/)**

or take the latest installer from
[GitHub Releases](https://github.com/vantlab0/VV2/releases/latest).

Requirements: Windows 10/11 64-bit, 8 GB RAM or more, a microphone and
headphones. An NVIDIA GPU is optional but makes synthesis much faster.

## Quick start

1. Run the installer. It installs everything and offers to install VB-Cable.
2. Accept the Windows admin prompt for VB-Cable, then reboot.
3. Open **vv2** and add a voice: *Record voice* or *Upload audio* (5–15 s of
   clean speech works best).
4. Type something and press **Speak**.
5. For calls, open **Live Call**, choose `CABLE Input` as the output and
   `CABLE Output` as the microphone in your call app, then press **Go Live**.

## Updates (OTA)

vv2 updates itself. On startup – or when you press **Check for updates** – it
reads `version.json` from the download server (GitHub Releases is the
fallback), compares build numbers, downloads the new installer, verifies its
SHA-256 against the manifest, runs it silently and reopens itself. Voice
models live outside the app folder, so they survive updates.

The build number is stamped at build time (GitHub run number in CI, git commit
count locally); the workflow publishes `version.json` next to the installer.

## Code signing (optional)

Unsigned installers trigger Windows SmartScreen ("Windows protected your PC").
Signing requires an Authenticode code-signing certificate (OV or EV) or a
cloud signing service such as Azure Trusted Signing. A certificate is issued
by a CA after identity verification – the project cannot generate one for you.

Once you have a `.pfx`:

- GitHub: add `WINDOWS_CERT_PFX_BASE64` (base64 of the .pfx) and
  `WINDOWS_CERT_PASSWORD` as repository secrets. The workflow signs both
  `vv2.exe` and `vv2-Setup.exe`.
- Locally: set `VV2_PFX_PATH` and `VV2_PFX_PASSWORD`, then run
  `build_exe.bat` / `build_setup.bat`.

EV certificates get SmartScreen reputation immediately; OV certificates build
it over time. Many modern certificates are HSM-bound and cannot be exported as
a `.pfx` – in that case use Azure Trusted Signing or your CA's cloud signing
tool.

## How it works

```
                    ┌──────────── Voice Studio ────────────┐
  audio file ──────►│ voice library ──► OmniVoice ──► WAV  │
  microphone ──────►│  (cloned prompt)                     │
                    └──────────────────────────────────────┘

                    ┌──────────── Live Call ───────────────┐
  microphone ──────►│ VAD ──► Whisper ──► OmniVoice ──┐    │
                    │                               ▼    │
                    │        virtual cable ◄── playback    │
                    └──────────────────────────────────────┘
                                   │
                                   ▼
                         WhatsApp / Discord / Zoom
```

| Engine | Direction | Notes |
| --- | --- | --- |
| **OmniVoice TTS** | text → speech | Default. 600+ languages, zero-shot cloning. |
| **Seed-VC** | speech → speech | Optional. Zero-shot conversion, preserves intonation. Needs a CUDA GPU for real time. |
| **RVC** | speech → speech | Optional. Requires a trained `.pth` model. Needs a CUDA GPU for real time. |

Voice conversion is not a voice changer shortcut: it needs the optional
backend installed and, realistically, a GPU. The TTS engine works on CPU,
slower.

## Configuration

| What | Where |
| --- | --- |
| Settings | `%APPDATA%\vv2\config.json` |
| Voice library | `%APPDATA%\vv2\voices\` |
| Voice models | `%LOCALAPPDATA%\vv2\models\` |

Settings are also editable in the app: speed, diffusion steps, Whisper model,
language, VAD sensitivity, silence timeout, monitor device, download mirror.

## Development

Requirements: Python 3.10+ on Windows (Linux/macOS work for development, but
the virtual-mic flow targets Windows).

```powershell
git clone https://github.com/vantlab0/VV2.git
cd VV2
.\install.bat          # or: python installer.py
.\run.bat              # or: .venv\Scripts\python -m omnivoice_live
```

The Python package is `omnivoice_live`; the product name is vv2.

### Project layout

| Path | Responsibility |
| --- | --- |
| `src/omnivoice_live/ui.py` | PySide6 main window, record dialog |
| `src/omnivoice_live/theme.py` | white/red stylesheet |
| `src/omnivoice_live/pipeline.py` | live TTS pipeline (capture → ASR → TTS → playback) |
| `src/omnivoice_live/conversion.py` | Seed-VC / RVC backends and chunked conversion |
| `src/omnivoice_live/tts.py` | shared OmniVoice service, studio generator, TTS worker |
| `src/omnivoice_live/audio_io.py` | devices, microphone capture, playback |
| `src/omnivoice_live/vad.py` | WebRTC VAD utterance segmentation |
| `src/omnivoice_live/asr.py` | faster-whisper worker |
| `src/omnivoice_live/recorder.py` | voice-sample recording |
| `src/omnivoice_live/voices.py` | voice library |
| `src/omnivoice_live/model_store.py` | model folders and downloads |
| `src/omnivoice_live/vbcable.py` | VB-Cable installation |
| `src/omnivoice_live/setup_ui.py` | first-run welcome and model download |
| `installer.py` | one-click setup with live status |
| `packaging/` | PyInstaller spec, Inno Setup script, model prep |
| `server/upload_server.py` | authenticated build upload endpoint |

### Building the Windows installer

```powershell
.\build_exe.bat      # PyInstaller -> dist\vv2\vv2.exe
.\build_setup.bat    # Inno Setup -> dist\vv2-Setup.exe
```

`build_setup.bat models` additionally bundles the voice weights (offline
installer). The GitHub Actions workflow builds both variants:

- every successful build publishes `vv2-Setup.exe` as the `latest` release;
- a **bundle_models** run produces the offline installer and uploads it to the
  VPS instead (the single `.exe` limit is ~4.2 GB).

## Troubleshooting

**The model download never finishes.** The weights are several gigabytes.
vv2 shows how much has arrived and automatically falls back to
`https://hf-mirror.com` when `huggingface.co` is unreachable. You can set a
mirror in *Settings → Model downloads* (restart required) or with
`HF_ENDPOINT`. Partial downloads resume after restart.

**No virtual microphone in a call.** Install VB-Cable from the banner in
*Live Call*, accept the admin prompt, reboot, then select `CABLE Output` as the
microphone in the call app.

**Speech takes a long time on CPU.** Lower *Diffusion steps* to 8–16, use
`base.en` for recognition, and keep sentences short. A GPU machine is the real
fix.

## Privacy and responsible use

- Audio is processed locally; nothing is uploaded.
- Model weights are downloaded once from Hugging Face (or a mirror).
- Voice cloning must only be used with your own voice or with explicit
  permission from the person whose voice it is. Impersonation without consent
  can be illegal; vv2 asks for confirmation on first run.

## License

Apache-2.0. vv2 builds on [OmniVoice](https://github.com/k2-fsa/OmniVoice),
[faster-whisper](https://github.com/SYSTRAN/faster-whisper),
[Seed-VC](https://github.com/Plachtaa/seed-vc) and
[RVC](https://github.com/RVC-Project/Retrieval-based-Voice-Conversion-WebUI);
each keeps its own license. VB-Cable is donationware by
[VB-Audio](https://vb-audio.com/Cable/).
