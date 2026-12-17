from __future__ import annotations

import json
import re
import shutil
from dataclasses import asdict, dataclass
from pathlib import Path


def _slug(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]+", "-", name).strip("-").lower() or "voice"


@dataclass
class VoiceProfile:
    name: str
    language: str = "en"
    ref_audio: str = ""
    prompt_file: str = ""


class VoiceStore:
    """A folder of cloned voices: reference WAV + encoded OmniVoice prompt."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.index_file = self.root / "voices.json"
        self._voices: dict[str, VoiceProfile] = {}
        self.active: str | None = None
        self._load()

    def _load(self) -> None:
        if not self.index_file.exists():
            return
        try:
            data = json.loads(self.index_file.read_text("utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        for item in data.get("voices", []):
            try:
                profile = VoiceProfile(**item)
            except TypeError:
                continue
            self._voices[profile.name] = profile
        self.active = data.get("active")

    def save(self) -> None:
        payload = {
            "voices": [asdict(voice) for voice in self._voices.values()],
            "active": self.active,
        }
        self.index_file.write_text(json.dumps(payload, indent=2), "utf-8")

    def names(self) -> list[str]:
        return sorted(self._voices)

    def get(self, name: str) -> VoiceProfile | None:
        return self._voices.get(name)

    def active_profile(self) -> VoiceProfile | None:
        return self._voices.get(self.active) if self.active else None

    def set_active(self, name: str) -> None:
        if name in self._voices:
            self.active = name
            self.save()

    def add(self, profile: VoiceProfile, ref_wav: Path, prompt) -> VoiceProfile:
        """Persist a reference wav and an encoded OmniVoice prompt."""
        slug = _slug(profile.name)
        dest_audio = self.root / f"{slug}.wav"
        dest_prompt = self.root / f"{slug}.pt"
        shutil.copy2(ref_wav, dest_audio)
        prompt.save(str(dest_prompt))
        profile.ref_audio = str(dest_audio)
        profile.prompt_file = str(dest_prompt)
        self._voices[profile.name] = profile
        if self.active is None:
            self.active = profile.name
        self.save()
        return profile

    def remove(self, name: str) -> None:
        profile = self._voices.pop(name, None)
        if profile is None:
            return
        for path in (profile.ref_audio, profile.prompt_file):
            if path:
                Path(path).unlink(missing_ok=True)
        if self.active == name:
            self.active = None
        self.save()
