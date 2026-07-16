from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Callable

from transformers import MarianMTModel, MarianTokenizer

from .models import SubtitleCue


class TranslationError(RuntimeError):
    pass


MODELS = {
    "Tiếng Việt": "Helsinki-NLP/opus-mt-zh-vi",
}


def _key(text: str, target_language: str) -> str:
    return hashlib.sha256(f"{target_language}\0{text.strip()}".encode("utf-8")).hexdigest()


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
    hits = sum(1 for cue in cues if _key(cue.text, target_language) in memory)
    missing = [cue for cue in cues if _key(cue.text, target_language) not in memory]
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
            texts = [cue.text.replace("\n", " ").strip() for cue in batch]
            try:
                tokens = tokenizer(texts, return_tensors="pt", padding=True, truncation=True, max_length=512)
                generated = model.generate(**tokens, max_new_tokens=512, num_beams=4)
                translated = tokenizer.batch_decode(generated, skip_special_tokens=True)
            except Exception as error:
                raise TranslationError(f"Dịch thất bại tại batch {offset // batch_size + 1}: {error}") from error
            for cue, text in zip(batch, translated):
                memory[_key(cue.text, target_language)] = text.strip()
            save_memory(memory_path, memory)
            if progress_callback:
                progress_callback(min(99, int(min(offset + len(batch), len(missing)) * 100 / len(missing))))
    if stage_callback:
        stage_callback("Đang ghép bản dịch với timestamp gốc")
    result = [
        SubtitleCue(cue.start_ms, cue.end_ms, memory.get(_key(cue.text, target_language), cue.text), "translation")
        for cue in cues
    ]
    if progress_callback:
        progress_callback(100)
    return result, hits, len(missing)

