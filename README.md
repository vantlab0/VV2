# vv2

A desktop voice-cloning studio and live-call microphone built with PySide6 and
[OmniVoice](https://github.com/k2-fsa/OmniVoice).

- **Voice Studio** – upload any audio file or record a sample, then speak any
  text in the cloned voice.
- **Live Call** – your microphone becomes a virtual microphone: you speak, the
  other side hears the cloned voice (mic → VAD → Whisper → OmniVoice → virtual
  cable → WhatsApp/Discord/Zoom).
- **Setup installer** – installs PyTorch, OmniVoice, Whisper, audio libraries
  and the UI toolkit with live status output.

> **This is a text-to-speech pipeline, not a voice changer.** Your words are
> preserved; your intonation is not. Expect 1–3 s latency on CPU.
>
> Only clone voices you own or have written permission to use. Impersonation
> without consent may be illegal.

## Requirements

- Windows 11 (first target), Python 3.10/3.11
- [VB-Audio Virtual Cable](https://vb-audio.com/Cable/) for the virtual mic
- Headphones (open-mic mode without echo cancellation feeds call audio back)
- 8 GB+ RAM; a GPU speeds up cloning a lot

## Install

Double-click **`install.bat`** (or run `python installer.py`).

The setup window does everything for you:

1. checks your Python version,
2. creates `.venv`,
3. detects your graphics card and installs the matching PyTorch build
   (CUDA for NVIDIA, CPU otherwise),
4. installs vv2 and all its libraries,
5. pre-downloads the OmniVoice and Whisper voice models,
6. verifies the imports and detects VB-Cable,
7. opens the app automatically when it finishes (optional checkbox).

Everything is logged live in the installer window (behind *Show installation
details*). The model weights are also downloaded automatically on first use if
you skip that step.

Then start the app any time with **`run.bat`** (or `.venv\Scripts\python -m omnivoice_live`).

## First run

- A short welcome screen explains the three steps and asks you to confirm that
  you only clone voices you own or have permission to use.
- If the voice model is not cached yet, the app downloads it with a progress
  dialog (one time only).
- Audio devices are configured automatically: the VB-Cable output is selected
  for calls when present, and your default speakers are used for monitoring.
- If VB-Cable is missing, a banner in **Live Call** links to the free download.

## Route the virtual microphone

1. The setup can install VB-Cable for you (accept the Windows admin prompt,
   then reboot). You can also do it later from the *Install VB-Cable* banner in
   **Live Call**.
2. In the app's **Live Call** tab choose `CABLE Input (VB-Audio Virtual Cable)`
   as **To call (virtual mic)**.
3. Choose your headphones as **Monitor** so you hear what the caller hears.
4. In Windows sound settings set **CABLE Output** as the default recording
   device, or pick it directly in WhatsApp's microphone settings.

## Using the app

**Voice Studio**

- *Upload audio…* – any WAV/FLAC/MP3/OGG/M4A clip, ideally 5–15 s of clean
  speech. You can optionally give the reference transcript; leave it empty and
  OmniVoice auto-transcribes it with Whisper.
- *Record voice* – records from your mic with a live level meter, then saves
  the sample to your voice library.
- Type text in the input bar and press the red **Speak** button (bottom-right of
  the bar). Generated speech plays immediately; **Save WAV…** exports it.
- **Speed** and **Diffusion steps** control the clone. More steps = better
  quality but slower.

**Live Call**

- Pick a voice engine first:
  - **Speech clone (OmniVoice TTS)** – your speech is transcribed and re-spoken.
  - **Voice changer: Seed-VC** – zero-shot conversion; needs the
    [Seed-VC](https://github.com/Plachtaa/seed-vc) repo and its requirements
    installed, plus a reference voice sample.
  - **Voice changer: RVC** – needs a trained `.pth` model (and optional
    `.index`); install with `pip install rvc-python`.
- Pick mic, virtual cable and monitor devices, then **Go Live**.
- Recognized speech appears in the transcript (TTS mode).
- Switch voices from the studio list even during a call.
- The half-duplex gate (Settings) stops the TTS engine from transcribing its
  own synthesized voice.

> Voice conversion is GPU territory. Seed-VC's real-time mode targets roughly
> 430 ms end-to-end on an RTX 3060-class GPU; RVC is similar. On CPU the chunks
> will not keep up with real time, the app will start skipping audio, and the
> experience will be choppy. OmniVoice TTS is the only engine that is even
> borderline on CPU.

**Settings**

- Whisper model (`base.en` fastest, `medium.en` most accurate)
- Language (English or auto-detect)
- VAD sensitivity, end-of-sentence silence, max utterance length
- Mute-while-speaking, number/date normalization

Settings are stored in `%APPDATA%\vv2\config.json`; voices in
`%APPDATA%\vv2\voices\`.

## CPU performance and tuning

OmniVoice is a 0.6B diffusion-style model. On CPU the real-time factor can be
close to or above 1, so a sentence may take a few seconds to synthesize.

- Lower **Diffusion steps** to 8–16.
- Use `base.en` for ASR.
- Speak short sentences and pause between them.
- Use headphones and keep the half-duplex gate enabled.
- If latency is still too high, run on a GPU machine.

## Bundle the voice models (offline installer)

By default the installer is small and the voice models are downloaded during
setup / first launch. To build a fully offline installer with the weights
inside:

```powershell
.\build_exe.bat
.\build_setup.bat models
```

or run the workflow with **bundle_models** checked (*Actions → Build vv2
Windows installer → Run workflow*).

Sizes:

- OmniVoice TTS weights: ~3.1 GiB
- Live speech recognition (`faster-whisper-small.en`): ~0.46 GiB

The optional reference-audio Whisper (`whisper-large-v3-turbo`, ~1.6 GiB) is
left out of bundled builds because a single Inno Setup `.exe` is limited to
about 4.2 GB. It downloads on demand if you use auto-transcription; passing a
reference transcript avoids that.

The models are copied to `%LOCALAPPDATA%\vv2\models` during installation and
loaded by local path, so nothing is written into Program Files and no Hugging
Face cache duplication bloats the installer.

**Hosting note:** GitHub Releases limit each asset to 2 GiB, so the workflow
only publishes the release for the normal build. The offline installer is
available as an Actions artifact; copy it to your own server (e.g. the VPS
serving `mingbai.vantlabltd.com`) and point the download page at it.

CUDA is never bundled: the build always installs the CPU PyTorch wheels.

## Troubleshooting

### The model download never finishes

The voice weights are several gigabytes, so the first download can take
10–30 minutes. The app shows how much has arrived ("X GiB on disk so far").

If that number stops growing, the connection to `huggingface.co` is blocked or
stalled:

- vv2 automatically switches to `https://hf-mirror.com` when
  `huggingface.co` is unreachable.
- You can set a mirror manually in **Settings → Model downloads** (applies
  after restart) or with the environment variable
  `HF_ENDPOINT=https://hf-mirror.com`.
- Partial downloads resume where they left off: close and reopen the app.
- Downloads also time out instead of hanging forever; a failed attempt shows a
  **Retry** button.
- If you build the offline installer (`build_setup.bat models`), the weights
  are already included and no download happens at all.

### No audio device / VB-Cable missing

Install VB-Cable from the banner in **Live Call** (accept the Windows admin
prompt, then reboot). The app auto-selects `CABLE Input` once it exists.

## Development

```bash
python -m venv .venv
.venv/Scripts/activate        # or .venv/bin/activate
pip install torch torchaudio --index-url https://download.pytorch.org/whl/cpu
pip install -e .
python -m omnivoice_live
```

| Module | Responsibility |
| --- | --- |
| `audio_io.py` | device enumeration, mic capture, playback to virtual mic + monitor |
| `vad.py` | WebRTC VAD utterance segmentation |
| `asr.py` | faster-whisper transcription worker |
| `tts.py` | shared OmniVoice service, studio generator, live synthesis worker |
| `conversion.py` | Seed-VC / RVC converters and the chunked conversion pipeline |
| `pipeline.py` | capture → ASR → TTS → playback wiring |
| `recorder.py` | microphone recording for voice samples |
| `voices.py` | voice library (reference WAV + encoded prompt) |
| `theme.py` | white/red stylesheet |
| `setup_ui.py` | first-run welcome and one-time model download |
| `ui.py` | PySide6 main window and record dialog |
| `config.py` | persisted settings |
| `installer.py` | one-click tkinter setup with live status |

## Voice conversion setup

The converters are optional and lazy-loaded, so the app runs fine without them.

**RVC**

```powershell
.\.venv\Scripts\activate
pip install rvc-python
```

Then in the app: *Live Call → Voice engine → RVC*, browse to your `.pth`
model (and optional `.index`), pick a pitch method, and press *Go Live*.
rvc-python downloads its hubert/rmvpe helper models on first run.

**Seed-VC**

```powershell
git clone https://github.com/Plachtaa/seed-vc third_party/seed-vc
.\.venv\Scripts\activate
pip install -r third_party/seed-vc/requirements.txt
```

Then in the app: *Live Call → Voice engine → Seed-VC*, point the
**Seed-VC folder** at `third_party/seed-vc`, pick a reference voice (any voice
sample from Voice Studio), and press *Go Live*.

Both stacks are heavy and meant for a CUDA GPU. If the requirements conflict
with the OmniVoice environment, use a separate machine/venv for conversion.

## Roadmap

- Push-to-talk hotkey
- Streaming ASR partials
- Signed Windows installer / auto-update
