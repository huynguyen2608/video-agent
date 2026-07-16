from __future__ import annotations

import base64
from dataclasses import dataclass
from pathlib import Path
import subprocess
from typing import Callable
import wave

from piper import PiperVoice

from .models import SubtitleCue


class TtsError(RuntimeError):
    pass


@dataclass(frozen=True)
class Voice:
    name: str
    culture: str
    gender: str


PIPER_VI_ID = "piper:vi_VN-vais1000-medium"


def vietnamese_piper_model() -> Path | None:
    root = Path(__file__).resolve().parent.parent / ".models" / "vi_VN-vais1000-medium"
    matches = list(root.rglob("vi_VN-vais1000-medium.onnx"))
    return matches[0] if matches else None


def _powershell(command: str, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise TtsError(str(error)) from error


def list_sapi_voices() -> list[Voice]:
    command = (
        "Add-Type -AssemblyName System.Speech; "
        "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$s.GetInstalledVoices() | ForEach-Object { $_.VoiceInfo.Name+'|'+$_.VoiceInfo.Culture.Name+'|'+$_.VoiceInfo.Gender }"
    )
    result = _powershell(command, timeout=20)
    if result.returncode != 0:
        raise TtsError(result.stderr.strip() or "Không thể đọc Windows Speech voices")
    voices = []
    for line in result.stdout.splitlines():
        parts = line.strip().split("|")
        if len(parts) == 3:
            voices.append(Voice(*parts))
    return voices


def synthesize_sapi(text: str, voice_name: str, output: Path, rate: int = 0) -> Path:
    if not text.strip():
        raise TtsError("Không thể đọc câu trống.")
    output.parent.mkdir(parents=True, exist_ok=True)
    encoded = base64.b64encode(text.encode("utf-16-le")).decode("ascii")
    voice_encoded = base64.b64encode(voice_name.encode("utf-16-le")).decode("ascii")
    output_encoded = base64.b64encode(str(output.resolve()).encode("utf-16-le")).decode("ascii")
    command = (
        "Add-Type -AssemblyName System.Speech; "
        "$decode={param($v)[Text.Encoding]::Unicode.GetString([Convert]::FromBase64String($v))}; "
        f"$text=&$decode '{encoded}'; $voice=&$decode '{voice_encoded}'; $path=&$decode '{output_encoded}'; "
        "$s=New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "try {$s.SelectVoice($voice)} catch { throw 'Voice not installed: '+$voice }; "
        f"$s.Rate={max(-10, min(10, int(rate)))}; $s.SetOutputToWaveFile($path); $s.Speak($text); $s.Dispose()"
    )
    result = _powershell(command, timeout=120)
    if result.returncode != 0 or not output.is_file():
        output.unlink(missing_ok=True)
        raise TtsError(result.stderr.strip() or result.stdout.strip() or "Windows Speech không thể tạo WAV")
    return output


def synthesize_piper_vietnamese(text: str, output: Path) -> Path:
    model = vietnamese_piper_model()
    if not model:
        raise TtsError("Chưa cài model Piper tiếng Việt.")
    if not text.strip():
        raise TtsError("Không thể đọc câu trống.")
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        voice = PiperVoice.load(model, model.with_suffix(model.suffix + ".json"))
        with wave.open(str(output), "wb") as wav_file:
            voice.synthesize_wav(text, wav_file)
    except Exception as error:
        output.unlink(missing_ok=True)
        raise TtsError(f"Piper tiếng Việt không thể tạo WAV: {error}") from error
    if not output.is_file():
        raise TtsError("Piper tiếng Việt không tạo được WAV.")
    return output


def synthesize_cues(
    cues: list[SubtitleCue], voice_name: str, output_directory: Path,
    progress_callback: Callable[[int], None] | None = None,
    stage_callback: Callable[[str], None] | None = None,
    is_cancelled: Callable[[], bool] | None = None,
) -> list[Path]:
    if not cues:
        raise TtsError("Chưa có cue để lồng tiếng.")
    paths = []
    for index, cue in enumerate(cues, start=1):
        if is_cancelled and is_cancelled():
            raise TtsError("Tác vụ đã bị hủy")
        if stage_callback:
            stage_callback(f"Đang tạo giọng câu {index}/{len(cues)}")
        path = output_directory / f"segment-{index:05d}.wav"
        if voice_name == PIPER_VI_ID:
            synthesize_piper_vietnamese(cue.text, path)
        else:
            synthesize_sapi(cue.text, voice_name, path)
        paths.append(path)
        if progress_callback:
            progress_callback(int(index * 100 / len(cues)))
    return paths
