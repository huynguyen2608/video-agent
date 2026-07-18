from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any
from uuid import uuid4


SCHEMA_VERSION = 1


@dataclass
class MediaAsset:
    origin_type: str = "local"
    path: str = ""
    source_url: str = ""
    managed_copy: bool = False
    size_bytes: int = 0
    suffix: str = ""
    duration_ms: int = 0
    width: int = 0
    height: int = 0
    frame_rate: float = 0.0
    video_codec: str = ""
    audio_codec: str = ""
    audio_channels: int = 0
    sample_rate: int = 0
    container_format: str = ""
    proxy_path: str = ""
    extracted_audio_path: str = ""
    dubbed_video_path: str = ""

    @property
    def display_name(self) -> str:
        if self.path:
            return Path(self.path).name
        return self.source_url or "Chưa có video"


@dataclass
class JobRecord:
    id: str = field(default_factory=lambda: str(uuid4()))
    kind: str = ""
    label: str = ""
    status: str = "pending"
    progress: int = 0
    output_path: str = ""
    error: str = ""
    stage: str = ""


@dataclass
class QueueItem:
    """A persistent download request. Items never modify the current editor asset."""
    id: str = field(default_factory=lambda: str(uuid4()))
    url: str = ""
    platform: str = ""
    title: str = ""
    status: str = "pending"
    progress: int = 0
    output_path: str = ""
    error: str = ""


@dataclass
class PipelineSettings:
    source_language: str = "Tự động nhận diện"
    target_language: str = "Tiếng Việt"
    processing_mode: str = "Offline"
    tts_style: str = "natural"
    subtitles_enabled: bool = True
    dubbing_enabled: bool = False
    keep_original_audio: bool = True
    subtitle_position: str = "Dưới"
    subtitle_style: str = "Trắng viền đen"
    short_duration_seconds: int = 90
    short_aspect_ratio: str = "9:16"
    performance_profile: str = "Máy yếu"
    stt_segment_seconds: int = 600
    export_preset: str = "TikTok / Reels"
    rights_note: str = ""
    title_text: str = ""
    title_width: int = 200
    title_height: int = 40
    logo_path: str = ""
    logo_x: int = 24
    logo_y: int = 24
    logo_width: int = 120
    logo_height: int = 60
    logo_border_color: str = "Vàng"
    replacement_audio_path: str = ""
    replacement_audio_fit: str = "Cắt cuối"
    edit_aspect_ratio: str = "Giữ nguyên"
    edit_speed: float = 1.0
    edit_frame: str = "Không"
    edit_color: str = "Gốc"
    old_subtitle_mode: str = "Không che phụ đề cũ"
    audio_mode: str = "Giữ âm thanh gốc"


@dataclass
class SubtitleCue:
    start_ms: int
    end_ms: int
    text: str
    source: str = "import"

    @property
    def duration_ms(self) -> int:
        return max(0, self.end_ms - self.start_ms)


@dataclass
class Project:
    id: str = field(default_factory=lambda: str(uuid4()))
    name: str = "Dự án chưa đặt tên"
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    rights_confirmed: bool = False
    asset: MediaAsset = field(default_factory=MediaAsset)
    settings: PipelineSettings = field(default_factory=PipelineSettings)
    subtitle_cues: list[SubtitleCue] = field(default_factory=list)
    translation_cues: list[SubtitleCue] = field(default_factory=list)
    translation_language: str = ""
    jobs: list[JobRecord] = field(default_factory=list)
    queue_items: list[QueueItem] = field(default_factory=list)
    completed_steps: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["schema_version"] = SCHEMA_VERSION
        return payload

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "Project":
        return cls(
            id=payload.get("id", str(uuid4())),
            name=payload.get("name", "Dự án chưa đặt tên"),
            created_at=payload.get("created_at", datetime.now(timezone.utc).isoformat()),
            updated_at=payload.get("updated_at", datetime.now(timezone.utc).isoformat()),
            rights_confirmed=bool(payload.get("rights_confirmed", False)),
            asset=MediaAsset(**payload.get("asset", {})),
            settings=PipelineSettings(**payload.get("settings", {})),
            subtitle_cues=[SubtitleCue(**cue) for cue in payload.get("subtitle_cues", [])],
            translation_cues=[SubtitleCue(**cue) for cue in payload.get("translation_cues", [])],
            translation_language=payload.get("translation_language", ""),
            jobs=[JobRecord(**job) for job in payload.get("jobs", [])],
            queue_items=[QueueItem(**item) for item in payload.get("queue_items", [])],
            completed_steps=list(payload.get("completed_steps", [])),
        )

    def save(self, path: Path) -> None:
        self.updated_at = datetime.now(timezone.utc).isoformat()
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(path)

    @classmethod
    def load(cls, path: Path) -> "Project":
        return cls.from_dict(json.loads(path.read_text(encoding="utf-8")))
