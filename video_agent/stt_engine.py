from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

from faster_whisper import WhisperModel

from .models import SubtitleCue


class SttError(RuntimeError):
    pass


LANGUAGE_CODES = {
    "Tự động nhận diện": None,
    "Tiếng Trung": "zh",
    "Tiếng Việt": "vi",
    "Tiếng Anh": "en",
}


def transcribe_audio(
    audio_path: Path,
    model_name: str = "small",
    language_label: str = "Tự động nhận diện",
    progress_callback: Callable[[int], None] | None = None,
    stage_callback: Callable[[str], None] | None = None,
    is_cancelled: Callable[[], bool] | None = None,
) -> tuple[list[SubtitleCue], str, float]:
    if not audio_path.is_file():
        raise SttError("Không tìm thấy audio 16 kHz để phiên âm.")
    if stage_callback:
        stage_callback(f"Đang nạp model Whisper {model_name} · CPU int8")
    try:
        model = WhisperModel(model_name, device="cpu", compute_type="int8", local_files_only=True)
    except Exception as error:
        raise SttError(
            f"Không thể nạp model local “{model_name}”. Model chưa có trong cache hoặc không tương thích: {error}"
        ) from error
    if is_cancelled and is_cancelled():
        raise SttError("Tác vụ đã bị hủy")
    if stage_callback:
        stage_callback("Đang phát hiện lời nói và tạo timestamp")
    try:
        segments, info = model.transcribe(
            str(audio_path),
            language=LANGUAGE_CODES.get(language_label),
            beam_size=5,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 500},
            condition_on_previous_text=True,
        )
        duration = max(float(getattr(info, "duration", 0.0) or 0.0), 0.001)
        cues: list[SubtitleCue] = []
        for segment in segments:
            if is_cancelled and is_cancelled():
                raise SttError("Tác vụ đã bị hủy")
            text = segment.text.strip()
            if text and segment.end > segment.start:
                cues.append(SubtitleCue(int(segment.start * 1000), int(segment.end * 1000), text, "stt"))
            if progress_callback:
                progress_callback(min(99, int(segment.end * 100 / duration)))
    except SttError:
        raise
    except Exception as error:
        raise SttError(f"Phiên âm thất bại: {error}") from error
    if not cues:
        raise SttError("Không phát hiện được lời nói trong audio.")
    if progress_callback:
        progress_callback(100)
    return cues, str(info.language or "unknown"), float(info.language_probability or 0.0)


def save_transcript_cache(path: Path, cues: list[SubtitleCue], language: str, probability: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "language": language,
        "language_probability": probability,
        "cues": [
            {"start_ms": cue.start_ms, "end_ms": cue.end_ms, "text": cue.text, "source": cue.source}
            for cue in cues
        ],
    }
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def load_transcript_cache(path: Path) -> tuple[list[SubtitleCue], str, float]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    cues = [SubtitleCue(**cue) for cue in payload.get("cues", [])]
    return cues, payload.get("language", "unknown"), float(payload.get("language_probability", 0.0))

