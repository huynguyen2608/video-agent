from __future__ import annotations

import base64
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import subprocess
from typing import Callable
import wave

try:
    from piper import PiperVoice
except ImportError:  # Keep non-TTS app features and lightweight tests usable.
    PiperVoice = None

from .models import SubtitleCue


class TtsError(RuntimeError):
    pass


@dataclass(frozen=True)
class Voice:
    name: str
    culture: str
    gender: str


PIPER_VI_ID = "piper:vi_VN-vais1000-medium"
_PIPER_VOICE_CACHE: dict[str, object] = {}


def is_piper_voice(voice_name: str) -> bool:
    return voice_name.startswith("piper:")


def _piper_models_root() -> Path:
    return Path(__file__).resolve().parent.parent / ".models"


def piper_model_for_voice(voice_name: str) -> Path | None:
    """Find a locally installed Piper model by its stable UI identifier."""
    if not is_piper_voice(voice_name):
        return None
    model_name = voice_name.split(":", 1)[1]
    matches = list(_piper_models_root().rglob(f"{model_name}.onnx"))
    return matches[0] if matches else None


def vietnamese_piper_model() -> Path | None:
    return piper_model_for_voice(PIPER_VI_ID)


def list_vietnamese_piper_voices() -> list[tuple[str, str]]:
    """List discoverable Vietnamese Piper models without downloading anything.

    A model needs both ``.onnx`` and ``.onnx.json`` files in ``.models``.  This
    makes it safe for users to add licensed local male/female voices later.
    """
    voices: list[tuple[str, str]] = []
    for model in _piper_models_root().rglob("*.onnx"):
        name = model.stem
        normalized = name.casefold()
        if not any(marker in normalized for marker in ("vi_", "vi-vn", "vietnam", "vais")):
            continue
        if not model.with_suffix(model.suffix + ".json").is_file():
            continue
        label = name.replace("vi_VN-", "").replace("_", " ")
        voices.append((f"Piper tiếng Việt · {label} · Offline", f"piper:{name}"))
    voices.sort(key=lambda item: (item[1] != PIPER_VI_ID, item[0].casefold()))
    return voices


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


def _load_piper_vietnamese_voice(voice_name: str = PIPER_VI_ID) -> PiperVoice:
    if PiperVoice is None:
        raise TtsError("Chưa cài Piper TTS. Hãy chạy pip install -r requirements.txt.")
    model = piper_model_for_voice(voice_name)
    if not model:
        raise TtsError("Không tìm thấy model Piper tiếng Việt đã chọn.")
    key = str(model.resolve())
    if key not in _PIPER_VOICE_CACHE:
        try:
            _PIPER_VOICE_CACHE[key] = PiperVoice.load(model, model.with_suffix(model.suffix + ".json"))
        except Exception as error:
            raise TtsError(f"Không thể nạp model Piper tiếng Việt: {error}") from error
    return _PIPER_VOICE_CACHE[key]


def synthesize_piper_vietnamese(
    text: str, output: Path, voice: PiperVoice | None = None, voice_name: str = PIPER_VI_ID,
) -> Path:
    if not text.strip():
        raise TtsError("Không thể đọc câu trống.")
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        voice = voice or _load_piper_vietnamese_voice(voice_name)
        with wave.open(str(output), "wb") as wav_file:
            voice.synthesize_wav(text, wav_file)
    except Exception as error:
        output.unlink(missing_ok=True)
        raise TtsError(f"Piper tiếng Việt không thể tạo WAV: {error}") from error
    if not output.is_file():
        raise TtsError("Piper tiếng Việt không tạo được WAV.")
    return output


def plan_speech_cues(cues: list[SubtitleCue], style: str = "natural") -> list[SubtitleCue]:
    """Make natural speech phrases without changing the visible subtitle timeline.

    Subtitle timings are intentionally short and frequently split mid-sentence.
    Reading every row separately sounds mechanical, so neighbouring cues are only
    merged for TTS.  The original cue list remains untouched for the table, SRT,
    and ASS subtitle rendering.
    """
    profiles = {
        "story": (4, 10_000, 650, 150),
        "natural": (3, 8_000, 450, 120),
        "compact": (2, 5_000, 250, 80),
    }
    max_cues, max_span_ms, max_gap_ms, max_chars = profiles.get(style, profiles["natural"])
    groups: list[SubtitleCue] = []
    pending: list[SubtitleCue] = []

    def flush() -> None:
        if not pending:
            return
        text = " ".join(cue.text.strip() for cue in pending if cue.text.strip())
        if text:
            groups.append(SubtitleCue(pending[0].start_ms, pending[-1].end_ms, text, "tts-group"))
        pending.clear()

    for cue in cues:
        if not cue.text.strip():
            flush()
            continue
        if not pending:
            pending.append(cue)
            continue
        first, previous = pending[0], pending[-1]
        candidate_length = sum(len(item.text.strip()) for item in pending) + len(cue.text.strip()) + len(pending)
        can_join = (
            len(pending) < max_cues
            and cue.start_ms - previous.end_ms <= max_gap_ms
            and cue.end_ms - first.start_ms <= max_span_ms
            and candidate_length <= max_chars
        )
        if can_join:
            pending.append(cue)
        else:
            flush()
            pending.append(cue)
    flush()
    return groups


def synthesize_cues(
    cues: list[SubtitleCue], voice_name: str, output_directory: Path,
    progress_callback: Callable[[int], None] | None = None,
    stage_callback: Callable[[str], None] | None = None,
    is_cancelled: Callable[[], bool] | None = None,
) -> list[Path]:
    if not cues:
        raise TtsError("Chưa có cue để lồng tiếng.")
    output_directory.mkdir(parents=True, exist_ok=True)
    manifest_path = output_directory / "tts-cache.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
    except (OSError, ValueError, TypeError):
        manifest = {}
    piper_voice = None
    if is_piper_voice(voice_name):
        if stage_callback:
            stage_callback("Đang nạp Piper một lần cho toàn bộ lời thoại")
        piper_voice = _load_piper_vietnamese_voice(voice_name)
    paths = []
    reused = 0
    manifest_dirty = False
    for index, cue in enumerate(cues, start=1):
        if is_cancelled and is_cancelled():
            raise TtsError("Tác vụ đã bị hủy")
        path = output_directory / f"segment-{index:05d}.wav"
        signature = hashlib.sha256(f"{voice_name}\0{cue.text.strip()}".encode("utf-8")).hexdigest()
        cached = manifest.get(str(index)) == signature and path.is_file() and path.stat().st_size > 44
        if cached:
            reused += 1
        elif stage_callback and (index == 1 or index % 10 == 0 or index == len(cues)):
            stage_callback(f"Đang tạo giọng câu {index}/{len(cues)}")
        if not cached:
            if is_piper_voice(voice_name):
                synthesize_piper_vietnamese(cue.text, path, piper_voice, voice_name)
            else:
                synthesize_sapi(cue.text, voice_name, path)
            manifest[str(index)] = signature
            manifest_dirty = True
            if index % 10 == 0:
                try:
                    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
                    manifest_dirty = False
                except OSError:
                    pass
        paths.append(path)
        if progress_callback:
            progress_callback(int(index * 100 / len(cues)))
    if stage_callback and reused:
        stage_callback(f"Tái sử dụng cache giọng đọc: {reused}/{len(cues)} câu")
    if manifest_dirty:
        try:
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    return paths
