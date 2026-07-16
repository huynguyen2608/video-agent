from __future__ import annotations

from pathlib import Path

from .models import SubtitleCue


STYLE_PRESETS = {
    "Trắng viền đen": ("&H00FFFFFF", "&H00000000", "&H64000000", 0),
    "Vàng nổi bật": ("&H0000FFFF", "&H00000000", "&H64000000", 1),
    "Nền đen mờ": ("&H00FFFFFF", "&H00000000", "&H96000000", 0),
    "Song ngữ": ("&H00FFFFFF", "&H00000000", "&H78000000", 0),
    "Tùy chỉnh": ("&H00FFFFFF", "&H00000000", "&H64000000", 0),
}

POSITION = {"Dưới": (2, 52), "Giữa": (5, 30), "Trên": (8, 42), "Kéo trực tiếp trên preview": (2, 52), "Tự chọn vị trí": (2, 52)}


def _ass_time(milliseconds: int) -> str:
    value = max(0, int(milliseconds)) // 10
    hours, value = divmod(value, 360_000)
    minutes, value = divmod(value, 6_000)
    seconds, centiseconds = divmod(value, 100)
    return f"{hours}:{minutes:02d}:{seconds:02d}.{centiseconds:02d}"


def _escape(text: str) -> str:
    return text.replace("\\", r"\\").replace("{", r"\{").replace("}", r"\}").replace("\n", r"\N")


def build_ass(cues: list[SubtitleCue], width: int, height: int, preset: str, position: str) -> str:
    primary, outline_color, back, bold = STYLE_PRESETS.get(preset, STYLE_PRESETS["Trắng viền đen"])
    alignment, margin_v = POSITION.get(position, POSITION["Dưới"])
    width, height = width or 1920, height or 1080
    font_size, outline = max(28, round(height * 0.052)), max(2, round(height * 0.003))
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
ScaledBorderAndShadow: yes
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,{font_size},{primary},&H000000FF,{outline_color},{back},{-1 if bold else 0},0,0,0,100,100,0,0,1,{outline},1,{alignment},60,60,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = [f"Dialogue: 0,{_ass_time(c.start_ms)},{_ass_time(c.end_ms)},Default,,0,0,0,,{_escape(c.text)}" for c in cues if c.text.strip() and c.end_ms > c.start_ms]
    return header + "\n".join(events) + ("\n" if events else "")


def write_ass(path: Path, cues: list[SubtitleCue], width: int, height: int, preset: str, position: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(build_ass(cues, width, height, preset, position), encoding="utf-8-sig")
    return path
