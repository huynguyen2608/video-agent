from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
from typing import Callable

# Translation is deliberately local/offline. This also prevents Hugging Face
# telemetry/rate-limit warnings from leaking into the app's launcher console.
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

try:
    from transformers import MarianMTModel, MarianTokenizer
except ImportError:  # Let non-translation features and structural tests load.
    MarianMTModel = None
    MarianTokenizer = None
try:
    from huggingface_hub.utils import disable_progress_bars
    disable_progress_bars()
except Exception:
    pass

from .models import SubtitleCue


class TranslationError(RuntimeError):
    pass


MODELS = {
    "Tiếng Việt": "Helsinki-NLP/opus-mt-zh-vi",
}

# Bump this when preprocessing changes so an older, poor translation is not
# silently reused from memory.json.
TRANSLATION_CACHE_REVISION = "cue-v5"
_CJK_SPACE = re.compile(r"(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])")


def _normalize_source_text(text: str) -> str:
    """Keep Chinese word fragments together before the local MT model sees them."""
    compact = _CJK_SPACE.sub("", text.replace("\n", " "))
    return re.sub(r"\s+", " ", compact).strip()


def _translation_units(cues: list[SubtitleCue]) -> list[tuple[list[int], str]]:
    """Translate every cue independently so its text and timestamp stay paired.

    Combining neighbouring short cues can improve a sentence in isolation, but it
    also makes one Vietnamese translation span two original timestamps and leaves
    the following table row empty.  The editor and subtitle renderer need a
    strict one-to-one mapping, so contextual grouping belongs in a future review
    pass rather than in the export pipeline.
    """
    return [([index], _normalize_source_text(cue.text)) for index, cue in enumerate(cues)]


def _key(text: str, target_language: str, quality: str = "Offline") -> str:
    return hashlib.sha256(
        f"{TRANSLATION_CACHE_REVISION}\0{target_language}\0{quality}\0{_normalize_source_text(text)}".encode("utf-8")
    ).hexdigest()


def load_memory(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return {str(key): str(value) for key, value in payload.items()}
    except (OSError, ValueError, TypeError):
        return {}


def save_memory(path: Path, memory: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(memory, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def _cached_translation(memory: dict[str, str], text: str, target_language: str, quality: str) -> str:
    """An empty decoder result must never be treated as a valid cache hit."""
    return str(memory.get(_key(text, target_language, quality), "")).strip()


def translate_cues(
    cues: list[SubtitleCue],
    target_language: str,
    memory_path: Path,
    quality: str = "Offline",
    progress_callback: Callable[[int], None] | None = None,
    stage_callback: Callable[[str], None] | None = None,
    is_cancelled: Callable[[], bool] | None = None,
) -> tuple[list[SubtitleCue], int, int]:
    if not cues:
        raise TranslationError("Chưa có transcript để dịch.")
    model_name = MODELS.get(target_language)
    if not model_name:
        raise TranslationError(
            f"Chưa có model local cho {target_language}. Hãy chọn Tiếng Việt hoặc cài thêm adapter dịch Anh."
        )
    memory = load_memory(memory_path)
    units = _translation_units(cues)
    profiles = {
        "Tiết kiệm": (12, 2),
        "Cân bằng": (8, 4),
        "Chất lượng cao": (4, 5),
        "Tùy chỉnh": (8, 4),
        "Offline": (8, 4),
    }
    batch_size, beams = profiles.get(quality, profiles["Offline"])
    hits = sum(1 for _indexes, text in units if _cached_translation(memory, text, target_language, quality))
    missing = [(indexes, text) for indexes, text in units if not _cached_translation(memory, text, target_language, quality)]
    if missing:
        if MarianTokenizer is None or MarianMTModel is None:
            raise TranslationError("Chưa cài Transformers. Hãy chạy pip install -r requirements.txt.")
        if stage_callback:
            stage_callback(f"Đang nạp model dịch {model_name.split('/')[-1]}")
        try:
            tokenizer = MarianTokenizer.from_pretrained(model_name, local_files_only=True)
            model = MarianMTModel.from_pretrained(model_name, local_files_only=True)
        except Exception as error:
            raise TranslationError(f"Không thể nạp model dịch local: {error}") from error
        if stage_callback:
            stage_callback(f"Đang dịch {len(missing)} cue · chế độ {quality} · {beams} beam")
        for offset in range(0, len(missing), batch_size):
            if is_cancelled and is_cancelled():
                raise TranslationError("Tác vụ đã bị hủy")
            batch = missing[offset : offset + batch_size]
            texts = [text for _indexes, text in batch]
            try:
                tokens = tokenizer(texts, return_tensors="pt", padding=True, truncation=True, max_length=512)
                # Marian stores a default max_length in its generation config.
                # Pass one limit only to avoid the repeated Transformers warning.
                generated = model.generate(**tokens, max_length=512, num_beams=beams)
                translated = tokenizer.batch_decode(generated, skip_special_tokens=True)
            except Exception as error:
                raise TranslationError(f"Dịch thất bại tại batch {offset // batch_size + 1}: {error}") from error
            if len(translated) != len(batch):
                raise TranslationError("Model dịch trả về thiếu kết quả cho một batch.")
            empty_count = 0
            for (_indexes, source_text), text in zip(batch, translated):
                cleaned = text.strip()
                if cleaned:
                    memory[_key(source_text, target_language, quality)] = cleaned
                else:
                    # Do not cache empty strings: the next run can retry instead
                    # of silently keeping a blank subtitle forever.
                    empty_count += 1
            if empty_count and stage_callback:
                stage_callback(f"Có {empty_count} cue chưa nhận được bản dịch; sẽ không lưu cache trống")
            save_memory(memory_path, memory)
            if progress_callback:
                progress_callback(min(99, int(min(offset + len(batch), len(missing)) * 100 / len(missing))))
    if stage_callback:
        stage_callback("Đang ghép bản dịch với timestamp gốc")
    result = [SubtitleCue(cue.start_ms, cue.end_ms, "", "translation") for cue in cues]
    for indexes, source_text in units:
        first, last = indexes[0], indexes[-1]
        result[first] = SubtitleCue(
            cues[first].start_ms, cues[last].end_ms,
            _cached_translation(memory, source_text, target_language, quality), "translation",
        )
    if progress_callback:
        progress_callback(100)
    return result, hits, len(missing)
