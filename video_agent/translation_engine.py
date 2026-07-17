from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
from typing import Callable

from transformers import MarianMTModel, MarianTokenizer

from .models import SubtitleCue


class TranslationError(RuntimeError):
    pass


MODELS = {
    "Tiếng Việt": "Helsinki-NLP/opus-mt-zh-vi",
}

# Bump this when preprocessing changes so an older, poor translation is not
# silently reused from memory.json.
TRANSLATION_CACHE_REVISION = "context-v2"
_CJK_SPACE = re.compile(r"(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])")


def _normalize_source_text(text: str) -> str:
    """Keep Chinese word fragments together before the local MT model sees them."""
    compact = _CJK_SPACE.sub("", text.replace("\n", " "))
    return re.sub(r"\s+", " ", compact).strip()


def _translation_units(cues: list[SubtitleCue]) -> list[tuple[list[int], str]]:
    """Join only very short adjacent fragments; preserve normal subtitle timing."""
    units: list[tuple[list[int], str]] = []
    index = 0
    while index < len(cues):
        cue = cues[index]
        indexes = [index]
        texts = [cue.text]
        # A cue shorter than 1.5 s is commonly the first half of one sentence.
        while (
            len(indexes) < 2
            and cues[indexes[-1]].duration_ms <= 1500
            and index + 1 < len(cues)
            and cues[index + 1].start_ms - cues[indexes[-1]].end_ms <= 350
            and cues[index + 1].end_ms - cue.start_ms <= 5000
        ):
            index += 1
            indexes.append(index)
            texts.append(cues[index].text)
        units.append((indexes, _normalize_source_text(" ".join(texts))))
        index += 1
    return units


def _key(text: str, target_language: str) -> str:
    return hashlib.sha256(f"{TRANSLATION_CACHE_REVISION}\0{target_language}\0{_normalize_source_text(text)}".encode("utf-8")).hexdigest()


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


def translate_cues(
    cues: list[SubtitleCue],
    target_language: str,
    memory_path: Path,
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
    hits = sum(1 for _indexes, text in units if _key(text, target_language) in memory)
    missing = [(indexes, text) for indexes, text in units if _key(text, target_language) not in memory]
    if missing:
        if stage_callback:
            stage_callback(f"Đang nạp model dịch {model_name.split('/')[-1]}")
        try:
            tokenizer = MarianTokenizer.from_pretrained(model_name, local_files_only=True)
            model = MarianMTModel.from_pretrained(model_name, local_files_only=True)
        except Exception as error:
            raise TranslationError(f"Không thể nạp model dịch local: {error}") from error
        if stage_callback:
            stage_callback(f"Đang dịch {len(missing)} cue chưa có trong bộ nhớ")
        batch_size = 8
        for offset in range(0, len(missing), batch_size):
            if is_cancelled and is_cancelled():
                raise TranslationError("Tác vụ đã bị hủy")
            batch = missing[offset : offset + batch_size]
            texts = [text for _indexes, text in batch]
            try:
                tokens = tokenizer(texts, return_tensors="pt", padding=True, truncation=True, max_length=512)
                generated = model.generate(**tokens, max_new_tokens=512, num_beams=4)
                translated = tokenizer.batch_decode(generated, skip_special_tokens=True)
            except Exception as error:
                raise TranslationError(f"Dịch thất bại tại batch {offset // batch_size + 1}: {error}") from error
            for (_indexes, source_text), text in zip(batch, translated):
                memory[_key(source_text, target_language)] = text.strip()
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
            memory.get(_key(source_text, target_language), cues[first].text), "translation",
        )
    if progress_callback:
        progress_callback(100)
    return result, hits, len(missing)
