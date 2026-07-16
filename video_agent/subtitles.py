from __future__ import annotations

import re
from pathlib import Path

from .models import SubtitleCue


TIMESTAMP_PATTERN = re.compile(
    r"(?P<sh>\d{1,2}):(?P<sm>\d{2}):(?P<ss>\d{2})[,.](?P<sms>\d{3})\s*-->\s*"
    r"(?P<eh>\d{1,2}):(?P<em>\d{2}):(?P<es>\d{2})[,.](?P<ems>\d{3})"
)


def timestamp_to_ms(hours: str, minutes: str, seconds: str, milliseconds: str) -> int:
    return (((int(hours) * 60 + int(minutes)) * 60) + int(seconds)) * 1000 + int(milliseconds)


def ms_to_timestamp(milliseconds: int) -> str:
    milliseconds = max(0, int(milliseconds))
    hours, remainder = divmod(milliseconds, 3_600_000)
    minutes, remainder = divmod(remainder, 60_000)
    seconds, milliseconds = divmod(remainder, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{milliseconds:03d}"


def parse_srt(content: str) -> list[SubtitleCue]:
    normalized = content.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")
    blocks = re.split(r"\n\s*\n", normalized.strip()) if normalized.strip() else []
    cues: list[SubtitleCue] = []
    for block in blocks:
        lines = [line.rstrip() for line in block.split("\n")]
        timing_index = next((index for index, line in enumerate(lines) if "-->" in line), None)
        if timing_index is None:
            continue
        match = TIMESTAMP_PATTERN.search(lines[timing_index])
        if not match:
            continue
        groups = match.groupdict()
        start_ms = timestamp_to_ms(groups["sh"], groups["sm"], groups["ss"], groups["sms"])
        end_ms = timestamp_to_ms(groups["eh"], groups["em"], groups["es"], groups["ems"])
        text = "\n".join(line for line in lines[timing_index + 1 :] if line.strip()).strip()
        if text and end_ms > start_ms:
            cues.append(SubtitleCue(start_ms=start_ms, end_ms=end_ms, text=text))
    return cues


def serialize_srt(cues: list[SubtitleCue]) -> str:
    blocks = []
    for index, cue in enumerate(sorted(cues, key=lambda item: item.start_ms), start=1):
        blocks.append(
            f"{index}\n{ms_to_timestamp(cue.start_ms)} --> {ms_to_timestamp(cue.end_ms)}\n{cue.text.strip()}"
        )
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def load_srt(path: Path) -> list[SubtitleCue]:
    for encoding in ("utf-8-sig", "utf-8", "utf-16", "cp1258", "latin-1"):
        try:
            return parse_srt(path.read_text(encoding=encoding))
        except UnicodeDecodeError:
            continue
    raise ValueError("Không thể xác định bảng mã của tệp phụ đề")


def validate_cues(cues: list[SubtitleCue], media_duration_ms: int = 0) -> list[str]:
    issues: list[str] = []
    ordered = sorted(cues, key=lambda cue: cue.start_ms)
    for index, cue in enumerate(ordered):
        number = index + 1
        if cue.end_ms <= cue.start_ms:
            issues.append(f"Cue {number}: thời gian kết thúc không hợp lệ")
        if not cue.text.strip():
            issues.append(f"Cue {number}: nội dung trống")
        if cue.duration_ms < 400:
            issues.append(f"Cue {number}: hiển thị quá ngắn")
        if media_duration_ms and cue.end_ms > media_duration_ms:
            issues.append(f"Cue {number}: vượt quá thời lượng video")
        if index and cue.start_ms < ordered[index - 1].end_ms:
            issues.append(f"Cue {number}: chồng thời gian với cue trước")
    return issues

