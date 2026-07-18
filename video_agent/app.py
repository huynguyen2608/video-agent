from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

from PySide6.QtCore import QEvent, QObject, Qt, QSettings, QStandardPaths, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QCloseEvent, QDesktopServices, QPixmap
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (
    QApplication,
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QTabBar,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .models import JobRecord, MediaAsset, Project, QueueItem
from .downloader import (
    DownloaderError, SourceInfo, detect_source_platform, download_video, export_platform_cookies,
    inspect_source, validate_source_url,
)
from .douyin_discovery import (
    DiscoveryError, DiscoverySnapshot, append_download_manifest, fetch_hot_search, search_videos,
)
from .bilibili_discovery import fetch_bilibili_popular, search_bilibili_videos
from .media_engine import (
    MediaEngineError, build_timed_audio_track, burn_ass_subtitles, create_proxy, extract_audio,
    estimate_h264_size_bytes, inspect_capabilities, mux_dubbed_video, probe_media, render_edited_video,
    split_audio_segments,
)
from .styles import APP_STYLE
from .stt_engine import SttError, load_transcript_cache, save_transcript_cache, transcribe_audio
from .translation_engine import TranslationError, translate_cues
from .tts_engine import (
    PIPER_VI_ID, TtsError, is_piper_voice, list_piper_vietnamese_voices,
    list_sapi_voices, piper_model_for_voice, plan_speech_cues, synthesize_cues, vietnamese_piper_model,
)
from .subtitles import load_srt, ms_to_timestamp, parse_srt, serialize_srt, validate_cues
from .subtitle_render import write_ass


VIDEO_FILTER = "Video (*.mp4 *.mov *.mkv *.webm *.avi *.m4v);;Tất cả tệp (*)"
STEPS = ["Nguồn", "Lời thoại", "Dịch", "Phụ đề & Giọng", "Biên tập", "Xuất"]


class MediaWorker(QThread):
    progress = Signal(int)
    stage = Signal(str)
    completed = Signal(str)
    failed = Signal(str)

    def __init__(self, kind: str, source: Path, destination: Path, duration_ms: int):
        super().__init__()
        self.kind = kind
        self.source = source
        self.destination = destination
        self.duration_ms = duration_ms

    def run(self):
        try:
            function = create_proxy if self.kind == "proxy" else extract_audio
            self.stage.emit("Đang khởi tạo FFmpeg")
            result = function(
                self.source, self.destination, duration_ms=self.duration_ms,
                progress_callback=self.progress.emit, is_cancelled=self.isInterruptionRequested,
            )
            if self.isInterruptionRequested():
                self.failed.emit("Tác vụ đã bị hủy")
            else:
                self.stage.emit("Đang kiểm tra artifact đầu ra")
                self.completed.emit(str(result))
        except MediaEngineError as error:
            self.failed.emit(str(error))


class DownloadWorker(QThread):
    progress = Signal(int)
    stage = Signal(str)
    inspected = Signal(object)
    completed = Signal(str)
    failed = Signal(str)

    def __init__(self, operation: str, url: str, destination: Path | None = None,
                 cookie_browser: str | None = None, cookie_file: str | None = None,
                 cookie_platform: str = "douyin", max_height: int = 1080):
        super().__init__()
        self.operation = operation
        self.url = url
        self.destination = destination
        self.cookie_browser = cookie_browser
        self.cookie_file = cookie_file
        self.cookie_platform = cookie_platform
        self.max_height = max_height

    def run(self):
        try:
            if self.operation == "inspect":
                self.inspected.emit(inspect_source(
                    self.url, self.cookie_browser, self.cookie_file, self.stage.emit
                ))
            elif self.operation == "export_cookies":
                assert self.destination is not None and self.cookie_browser is not None
                path, count = export_platform_cookies(
                    self.cookie_browser, self.destination, self.cookie_platform, stage_callback=self.stage.emit
                )
                self.completed.emit(f"{path}|{count}")
            else:
                assert self.destination is not None
                path = download_video(
                    self.url, self.destination, self.progress.emit, self.isInterruptionRequested,
                    self.cookie_browser, self.cookie_file, self.stage.emit, self.max_height,
                )
                self.completed.emit(str(path))
        except DownloaderError as error:
            self.failed.emit(str(error))
        except Exception as error:
            self.failed.emit(f"Lỗi downloader không mong đợi: {error}")


class DiscoveryWorker(QThread):
    stage = Signal(str)
    completed = Signal(object)
    failed = Signal(str)

    def __init__(self, operation: str, cookie_file: str | None, output_root: Path,
                 keyword: str = "", limit: int = 30, sort_type: int = 0, publish_time: int = 0,
                 platform: str = "douyin"):
        super().__init__()
        self.operation = operation
        self.cookie_file = cookie_file
        self.output_root = output_root
        self.keyword = keyword
        self.limit = limit
        self.sort_type = sort_type
        self.publish_time = publish_time
        self.platform = platform

    def run(self):
        try:
            if self.isInterruptionRequested():
                raise DiscoveryError("Tác vụ đã bị hủy")
            if self.platform == "bilibili" and self.operation == "hot":
                snapshot = fetch_bilibili_popular(self.output_root, self.limit, self.stage.emit)
            elif self.platform == "bilibili":
                snapshot = search_bilibili_videos(self.output_root, self.keyword, self.limit, self.stage.emit)
            elif self.operation == "hot":
                snapshot = fetch_hot_search(
                    self.cookie_file, self.output_root, self.limit, self.stage.emit,
                )
            else:
                snapshot = search_videos(
                    self.cookie_file, self.output_root, self.keyword, limit=self.limit,
                    sort_type=self.sort_type, publish_time=self.publish_time,
                    stage_callback=self.stage.emit,
                )
            if self.isInterruptionRequested():
                raise DiscoveryError("Tác vụ đã bị hủy")
            self.completed.emit(snapshot)
        except DiscoveryError as error:
            self.failed.emit(str(error))
        except Exception as error:
            self.failed.emit(f"Lỗi khám phá Douyin không mong đợi: {error}")


class SttWorker(QThread):
    progress = Signal(int)
    stage = Signal(str)
    completed = Signal(object)
    failed = Signal(str)

    def __init__(self, source: Path, audio: Path, cache: Path, duration_ms: int,
                 model_name: str, language: str, segment_seconds: int = 900):
        super().__init__()
        self.source = source
        self.audio = audio
        self.cache = cache
        self.duration_ms = duration_ms
        self.model_name = model_name
        self.language = language
        self.segment_seconds = max(300, min(900, int(segment_seconds)))

    def run(self):
        try:
            if not self.audio.is_file():
                self.stage.emit("Đang tách audio WAV mono 16 kHz")
                extract_audio(
                    self.source, self.audio, duration_ms=self.duration_ms,
                    progress_callback=lambda value: self.progress.emit(int(value * 0.2)),
                    is_cancelled=self.isInterruptionRequested,
                )
            if self.duration_ms > self.segment_seconds * 1000:
                minutes = self.segment_seconds // 60
                self.stage.emit(f"Video dài: đang chia audio thành các đoạn tối đa {minutes} phút")
                parts = split_audio_segments(
                    self.audio, self.cache.parent / "stt-segments", self.segment_seconds, self.duration_ms,
                    progress_callback=lambda value: self.progress.emit(int(value * 0.2)),
                    is_cancelled=self.isInterruptionRequested,
                )
                cues, offset_ms, probabilities, detected_language = [], 0, [], self.language
                for index, part in enumerate(parts, start=1):
                    self.stage.emit(f"Đang nhận dạng đoạn {index}/{len(parts)}")
                    part_cues, language, probability = transcribe_audio(
                        part, self.model_name, self.language,
                        progress_callback=lambda value, i=index: self.progress.emit(
                            20 + int(((i - 1 + value / 100) / len(parts)) * 80)
                        ),
                        stage_callback=self.stage.emit, is_cancelled=self.isInterruptionRequested,
                    )
                    for cue in part_cues:
                        cue.start_ms += offset_ms
                        cue.end_ms += offset_ms
                    cues.extend(part_cues)
                    probabilities.append(probability)
                    detected_language = language or detected_language
                    offset_ms += probe_media(part).duration_ms
                language = detected_language
                probability = sum(probabilities) / len(probabilities) if probabilities else 0.0
            else:
                cues, language, probability = transcribe_audio(
                    self.audio, self.model_name, self.language,
                    progress_callback=lambda value: self.progress.emit(20 + int(value * 0.8)),
                    stage_callback=self.stage.emit,
                    is_cancelled=self.isInterruptionRequested,
                )
            self.stage.emit("Đang lưu transcript vào cache")
            save_transcript_cache(self.cache, cues, language, probability)
            self.completed.emit((cues, language, probability, str(self.audio)))
        except (MediaEngineError, SttError, OSError, ValueError) as error:
            self.failed.emit(str(error))


class TranslationWorker(QThread):
    progress = Signal(int)
    stage = Signal(str)
    completed = Signal(object)
    failed = Signal(str)

    def __init__(self, cues, target_language: str, memory_path: Path, quality: str = "Offline"):
        super().__init__()
        self.cues = list(cues)
        self.target_language = target_language
        self.memory_path = memory_path
        self.quality = quality

    def run(self):
        try:
            result, hits, translated = translate_cues(
                self.cues, self.target_language, self.memory_path, self.quality,
                self.progress.emit, self.stage.emit, self.isInterruptionRequested,
            )
            self.completed.emit((result, self.target_language, hits, translated))
        except (TranslationError, OSError, ValueError) as error:
            self.failed.emit(str(error))


class SubtitleRenderWorker(QThread):
    progress = Signal(int)
    stage = Signal(str)
    completed = Signal(str)
    failed = Signal(str)

    def __init__(self, source: Path, ass_path: Path, destination: Path, duration_ms: int):
        super().__init__()
        self.source, self.ass_path, self.destination = source, ass_path, destination
        self.duration_ms = duration_ms

    def run(self):
        try:
            self.stage.emit("Đang burn phụ đề ASS bằng FFmpeg")
            result = burn_ass_subtitles(
                self.source, self.ass_path, self.destination, self.duration_ms,
                self.progress.emit, self.isInterruptionRequested,
            )
            self.stage.emit("Đang kiểm tra video preview có phụ đề")
            probe_media(result)
            self.completed.emit(str(result))
        except MediaEngineError as error:
            self.failed.emit(str(error))


class TtsWorker(QThread):
    progress = Signal(int)
    stage = Signal(str)
    completed = Signal(str)
    failed = Signal(str)

    def __init__(self, source: Path, cues, voice: str, output_directory: Path, duration_ms: int, speech_style: str = "natural"):
        super().__init__()
        self.source, self.cues, self.voice = source, list(cues), voice
        self.output_directory, self.duration_ms = output_directory, duration_ms
        self.speech_style = speech_style

    def run(self):
        try:
            speech_cues = plan_speech_cues(self.cues, self.speech_style)
            self.stage.emit(f"Đã gom {len(self.cues)} cue thành {len(speech_cues)} cụm lời thoại tự nhiên")
            segments = synthesize_cues(
                speech_cues, self.voice, self.output_directory / "segments",
                progress_callback=lambda value: self.progress.emit(int(value * 0.55)),
                stage_callback=self.stage.emit, is_cancelled=self.isInterruptionRequested,
            )
            self.stage.emit(f"Đang ghép {len(segments)} cụm giọng vào đúng timestamp")
            track = build_timed_audio_track(
                segments, [cue.start_ms for cue in speech_cues], self.output_directory / "dubbed-track.m4a", self.duration_ms,
                progress_callback=lambda value: self.progress.emit(55 + int(value * 0.25)),
                is_cancelled=self.isInterruptionRequested,
            )
            self.stage.emit("Đang ghép audio lồng tiếng vào video")
            output = mux_dubbed_video(
                self.source, track, self.output_directory / "preview-dubbed.mp4", self.duration_ms,
                progress_callback=lambda value: self.progress.emit(80 + int(value * 0.20)),
                is_cancelled=self.isInterruptionRequested,
            )
            self.completed.emit(str(output))
        except (TtsError, MediaEngineError) as error:
            self.failed.emit(str(error))


class ExportWorker(QThread):
    progress = Signal(int)
    stage = Signal(str)
    completed = Signal(object)
    failed = Signal(str)

    def __init__(self, source: Path, output_directory: Path, cues, media_size: tuple[int, int],
                 project_name: str, settings: dict, enabled_outputs: dict[str, bool], duration_ms: int,
                 rights_note: str = ""):
        super().__init__()
        self.source, self.output_directory, self.cues = source, output_directory, list(cues)
        self.media_size, self.project_name, self.settings = media_size, project_name, settings
        self.enabled_outputs, self.duration_ms = enabled_outputs, duration_ms
        self.rights_note = rights_note.strip()

    def run(self):
        try:
            self.output_directory.mkdir(parents=True, exist_ok=True)
            render_settings = {
                key: self.settings[key]
                for key in (
                    "aspect_ratio", "speed", "frame", "color", "old_subtitle_mode", "audio_mode",
                    "replacement_audio_path", "replacement_audio_fit",
                )
            }
            logo_path = Path(str(self.settings.get("logo_path", "")))
            if logo_path.is_file():
                render_settings.update({
                    "logo_file": logo_path,
                    "logo_x": int(self.settings.get("logo_x", 24)),
                    "logo_y": int(self.settings.get("logo_y", 24)),
                    "logo_width": int(self.settings.get("logo_width", 120)),
                    "logo_height": int(self.settings.get("logo_height", 60)),
                })
            def subtitle_size(aspect_ratio: str) -> tuple[int, int]:
                return {"9:16": (720, 1280), "1:1": (1080, 1080), "16:9": (1280, 720)}.get(
                    aspect_ratio, self.media_size,
                )

            def create_ass(name: str, aspect_ratio: str):
                if not self.cues:
                    return None
                width, height = subtitle_size(aspect_ratio)
                return write_ass(
                    self.output_directory / name, self.cues, width, height,
                    self.settings["subtitle_style"], self.settings["subtitle_position"],
                )
            results: dict[str, str] = {}
            selected_count = sum(self.enabled_outputs.values())
            done = 0
            if self.enabled_outputs.get("full"):
                self.stage.emit("Đang render video hoàn chỉnh")
                full_ass = create_ass("subtitles-full.ass", render_settings["aspect_ratio"])
                output = render_edited_video(
                    self.source, self.output_directory / "full-video.mp4", subtitle_ass=full_ass,
                    duration_ms=self.duration_ms, progress_callback=lambda v: self.progress.emit(int(v / max(1, selected_count))),
                    is_cancelled=self.isInterruptionRequested, **render_settings,
                )
                probe_media(output)
                results["full"] = str(output)
                done += 1
                self.progress.emit(int(done * 100 / max(1, selected_count)))
            if self.isInterruptionRequested():
                raise MediaEngineError("Tác vụ đã bị hủy")
            if self.enabled_outputs.get("short"):
                self.stage.emit("Đang render video ngắn")
                short_settings = dict(render_settings)
                short_settings["aspect_ratio"] = self.settings["short_aspect_ratio"]
                short_settings["max_duration_seconds"] = self.settings["short_duration_seconds"]
                short_settings["preserve_landscape"] = True
                short_ass = create_ass("subtitles-short.ass", short_settings["aspect_ratio"])
                output = render_edited_video(
                    self.source, self.output_directory / "short-video.mp4", subtitle_ass=short_ass,
                    duration_ms=self.duration_ms, progress_callback=lambda v: self.progress.emit(int((done + v / 100) * 100 / max(1, selected_count))),
                    is_cancelled=self.isInterruptionRequested, **short_settings,
                )
                probe_media(output)
                results["short"] = str(output)
                done += 1
                self.progress.emit(int(done * 100 / max(1, selected_count)))
            if self.isInterruptionRequested():
                raise MediaEngineError("Tác vụ đã bị hủy")
            if self.enabled_outputs.get("content"):
                self.stage.emit("Đang tạo nội dung đăng bài")
                content = self.output_directory / "publish-content.md"
                title = self.project_name.strip() or self.source.stem
                preset = self.settings.get("export_preset", "TikTok / Reels")
                if "YouTube" in preset:
                    platform_notes = f"## YouTube\n- Tiêu đề: {title}\n- Thêm nguồn, quyền sử dụng và lời kêu gọi theo dõi.\n- Hashtag: #video #shorts\n\n"
                elif "Facebook" in preset:
                    platform_notes = f"## Facebook\n- Caption: {title}\n- Hashtag: #video #reels\n- Kiểm tra khung hình vuông trước khi đăng.\n\n"
                else:
                    platform_notes = f"## TikTok / Reels\n- Caption: {title}\n- Hashtag: #video #shorts #reels\n- Kiểm tra 3 giây đầu và vùng phụ đề.\n\n"
                content.write_text(
                    f"# {title}\n\n"
                    "## Tiêu đề đề xuất\n"
                    f"{title}\n\n"
                    + platform_notes
                    + "## Mô tả\n"
                    "Video đã được biên tập và bản địa hóa. Hãy kiểm tra bản quyền, thông tin nguồn và nội dung trước khi đăng.\n\n"
                    "## Hashtag\n#video #shorts #reels #tiktok\n\n"
                    "## Ghi chú đăng bài\n- Kiểm tra quyền sử dụng nội dung.\n- Rà soát phụ đề và âm thanh trước khi xuất bản.\n",
                    encoding="utf-8",
                )
                ledger = self.output_directory / "rights-ledger.md"
                ledger.write_text(
                    f"# Nhật ký quyền sử dụng\n\n"
                    f"- Dự án: {title}\n"
                    f"- Video nguồn: {self.source.name}\n"
                    f"- Trạng thái: người dùng đã xác nhận quyền sử dụng trong dự án.\n"
                    f"- Ghi chú: {self.rights_note or 'Chưa cung cấp ghi chú.'}\n\n"
                    "Tệp này là ghi chú nội bộ, không thay thế giấy phép hoặc sự cho phép của chủ sở hữu.\n",
                    encoding="utf-8",
                )
                results["content"] = str(content)
                done += 1
                self.progress.emit(100)
            self.completed.emit(results)
        except (MediaEngineError, OSError, ValueError) as error:
            self.failed.emit(str(error))


def human_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{value:.1f} TB"


def human_duration(milliseconds: int) -> str:
    seconds = max(0, milliseconds // 1000)
    hours, rest = divmod(seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes:02d}:{seconds:02d}"


class DropCard(QFrame):
    def __init__(self, on_file):
        super().__init__()
        self.on_file = on_file
        self.setObjectName("DropCard")
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(4)
        icon = QLabel("＋")
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon.setStyleSheet("font-size: 30px; color: #69adff;")
        title = QLabel("Import video từ máy")
        title.setObjectName("SectionTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hint = QLabel("Nhấp để chọn tệp hoặc kéo-thả video vào đây\nKhông sửa đổi video gốc")
        hint.setObjectName("Muted")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(icon)
        layout.addWidget(title)
        layout.addWidget(hint)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.on_file()
        super().mousePressEvent(event)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()


class ControlWheelGuard(QObject):
    """Keep the page scroll wheel from silently changing form values."""
    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.Wheel and isinstance(watched, (QComboBox, QSpinBox, QDoubleSpinBox)):
            event.ignore()
            return True
        return super().eventFilter(watched, event)


class SubtitleOverlay(QLabel):
    """Draggable, resizable subtitle guide displayed over the video preview."""
    resized = Signal(int, int)

    def __init__(self, parent, text: str = "Phụ đề xem trước"):
        super().__init__(text, parent)
        self._drag_offset = None
        self._resizing = False
        self.setMinimumSize(40, 30)
        self.resize(200, 40)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setWordWrap(True)
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self.setStyleSheet(
            "background: rgba(7, 14, 28, 235); color: #fff8d6; border: 3px dashed #ffd166; "
            "border-radius: 6px; font-size: 12px; font-weight: 700; padding: 3px;"
        )
        self.hide()

    def mousePressEvent(self, event):
        self._resizing = event.position().x() >= self.width() - 16 and event.position().y() >= self.height() - 16
        self._drag_offset = event.position().toPoint()
        self.setCursor(Qt.CursorShape.SizeFDiagCursor if self._resizing else Qt.CursorShape.ClosedHandCursor)
        event.accept()

    def mouseMoveEvent(self, event):
        if not self._drag_offset:
            return
        parent = self.parentWidget()
        point = event.position().toPoint()
        if self._resizing:
            width = max(self.minimumWidth(), self.width() + point.x() - self._drag_offset.x())
            height = max(self.minimumHeight(), self.height() + point.y() - self._drag_offset.y())
            self.resize(min(width, parent.width()), min(height, parent.height()))
            self.resized.emit(self.width(), self.height())
        else:
            target = self.pos() + point - self._drag_offset
            target.setX(max(0, min(target.x(), parent.width() - self.width())))
            target.setY(max(0, min(target.y(), parent.height() - self.height())))
            self.move(target)
        event.accept()

    def mouseReleaseEvent(self, event):
        self._drag_offset = None
        self._resizing = False
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        event.accept()

    def dropEvent(self, event):
        paths = [url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()]
        if paths:
            self.on_file(paths[0])
            event.acceptProposedAction()


class LogoOverlay(QLabel):
    """Movable/resizable image guide used to cover a source watermark or logo."""
    changed = Signal(int, int, int, int)
    select_requested = Signal()

    _border_colors = {
        "Vàng": "#ffd166",
        "Xanh cyan": "#39d9ff",
        "Hồng": "#ff6bb5",
        "Trắng": "#ffffff",
    }

    def __init__(self, parent):
        super().__init__("BẤM ĐỂ CHỌN ẢNH / ICON", parent)
        self._drag_offset = None
        self._resizing = False
        self._press_pos = None
        self._asset_path = ""
        self.setMinimumSize(24, 24)
        self.resize(120, 60)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setWordWrap(True)
        self.setScaledContents(True)
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self.set_border_color("Vàng")
        self.hide()

    def set_border_color(self, color_name: str):
        color = self._border_colors.get(color_name, self._border_colors["Vàng"])
        self.setStyleSheet(
            f"background: rgba(7, 14, 28, 210); color: {color}; border: 3px dashed {color}; "
            "border-radius: 6px; font-size: 11px; font-weight: 700; padding: 3px;"
        )

    def set_asset(self, path: str):
        self._asset_path = path
        pixmap = QPixmap(path) if path else QPixmap()
        if pixmap.isNull():
            self.setPixmap(QPixmap())
            self.setText("BẤM ĐỂ CHỌN ẢNH / ICON")
        else:
            self.setText("")
            self.setPixmap(pixmap)

    def mousePressEvent(self, event):
        self._resizing = event.position().x() >= self.width() - 16 and event.position().y() >= self.height() - 16
        self._drag_offset = event.position().toPoint()
        self._press_pos = self._drag_offset
        self.setCursor(Qt.CursorShape.SizeFDiagCursor if self._resizing else Qt.CursorShape.ClosedHandCursor)
        event.accept()

    def mouseMoveEvent(self, event):
        if not self._drag_offset:
            return
        parent = self.parentWidget()
        point = event.position().toPoint()
        if self._resizing:
            width = max(self.minimumWidth(), self.width() + point.x() - self._drag_offset.x())
            height = max(self.minimumHeight(), self.height() + point.y() - self._drag_offset.y())
            self.resize(min(width, parent.width()), min(height, parent.height()))
        else:
            target = self.pos() + point - self._drag_offset
            target.setX(max(0, min(target.x(), parent.width() - self.width())))
            target.setY(max(0, min(target.y(), parent.height() - self.height())))
            self.move(target)
        self.changed.emit(self.x(), self.y(), self.width(), self.height())
        event.accept()

    def mouseReleaseEvent(self, event):
        moved = self._press_pos is not None and (event.position().toPoint() - self._press_pos).manhattanLength() > 4
        resized = self._resizing
        self._drag_offset = None
        self._resizing = False
        self._press_pos = None
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self.changed.emit(self.x(), self.y(), self.width(), self.height())
        if not moved and not resized:
            self.select_requested.emit()
        event.accept()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.project = Project()
        self.project_path: Path | None = None
        self.current_media_path = ""
        self.active_worker: MediaWorker | None = None
        self.active_job: JobRecord | None = None
        self.pending_download_info: SourceInfo | None = None
        self.pending_cookie_browser: str | None = None
        self.pending_cookie_file: str | None = None
        self.subtitle_pipeline_next: str | None = None
        self.subtitle_pipeline_active = False
        self.queue_running = False
        self.queue_active_item: QueueItem | None = None
        self.queue_inspected_info: SourceInfo | None = None
        self.queue_phase = ""
        self.app_settings = QSettings("Video Agent", "Video Agent Desktop")
        self.control_wheel_guard = ControlWheelGuard(self)
        QApplication.instance().installEventFilter(self.control_wheel_guard)
        legacy_cookie = self.app_settings.value("downloader/cookie_file", "", str)
        self.cookie_files: dict[str, str | None] = {}
        for platform in ("douyin", "bilibili"):
            saved_cookie = self.app_settings.value(f"downloader/{platform}_cookie_file", "", str)
            if platform == "douyin" and not saved_cookie:
                saved_cookie = legacy_cookie
            self.cookie_files[platform] = saved_cookie if saved_cookie and Path(saved_cookie).is_file() else None
        self.cookie_platform = "douyin"
        self.cookie_file_path: str | None = self.cookie_files[self.cookie_platform]
        self.last_source_info: SourceInfo | None = None
        self.last_source_cookie_browser: str | None = None
        self.last_source_cookie_file: str | None = None
        self.job_started_at = 0.0
        self.job_dialog: QDialog | None = None
        self.job_dialog_title: QLabel | None = None
        self.job_dialog_stage: QLabel | None = None
        self.job_dialog_elapsed: QLabel | None = None
        self.job_dialog_progress: QProgressBar | None = None
        self.job_dialog_cancel: QPushButton | None = None
        self.job_dialog_log: QPlainTextEdit | None = None
        self.log_dialog: QDialog | None = None
        self.log_view: QPlainTextEdit | None = None
        self.activity_log: list[str] = []
        self._last_log_message = ""
        self._last_log_at = 0.0
        self._last_logged_progress = -10
        self.job_clock = QTimer(self)
        self.job_clock.setInterval(1000)
        self.job_clock.timeout.connect(self._update_job_elapsed)
        self.setWindowTitle("Video Agent Desktop")
        self.resize(1440, 900)
        self.setMinimumSize(1000, 700)

        self.audio_output = QAudioOutput(self)
        self.audio_output.setVolume(0.75)
        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.audio_output)
        self.player.durationChanged.connect(self._duration_changed)
        self.player.positionChanged.connect(self._position_changed)
        self.player.mediaStatusChanged.connect(self._media_status_changed)
        self.player.errorOccurred.connect(self._media_error)
        self.preview_priming = False
        self.preview_previous_volume = 0.75

        self._build_actions()
        self._build_ui()
        self._performance_profile_changed(self.performance_profile.currentIndex())
        self._sync_from_project()
        QTimer.singleShot(0, self._check_media_engine)

        self.autosave_timer = QTimer(self)
        self.autosave_timer.setInterval(30000)
        self.autosave_timer.timeout.connect(self.autosave)
        self.autosave_timer.start()

    def _build_actions(self):
        new_action = QAction("Dự án mới", self)
        new_action.setShortcut("Ctrl+N")
        new_action.triggered.connect(self.new_project)
        open_action = QAction("Mở dự án…", self)
        open_action.setShortcut("Ctrl+O")
        open_action.triggered.connect(self.open_project)
        save_action = QAction("Lưu dự án", self)
        save_action.setShortcut("Ctrl+S")
        save_action.triggered.connect(self.save_project)
        import_action = QAction("Import video…", self)
        import_action.setShortcut("Ctrl+I")
        import_action.triggered.connect(self.pick_local_video)

        menu = self.menuBar().addMenu("Dự án")
        menu.addActions([new_action, open_action, save_action])
        source_menu = self.menuBar().addMenu("Nguồn")
        source_menu.addAction(import_action)

    def _build_ui(self):
        self.menuBar().hide()
        root = QWidget()
        root.setObjectName("Root")
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._top_bar())

        self.pages = QStackedWidget()
        self.pages.setObjectName("MainPages")
        self.pages.addWidget(self._source_page())
        self.pages.addWidget(self._editor_page())
        self.main_tabs.currentChanged.connect(self.pages.setCurrentIndex)
        self.pages.currentChanged.connect(lambda index: self._sync_from_project() if index == 1 else None)
        outer.addWidget(self.pages, 1)
        self.setCentralWidget(root)
        self.statusBar().showMessage("Sẵn sàng · Chế độ Offline · Không phát sinh quota")

    def _top_bar(self):
        bar = QFrame()
        bar.setObjectName("TopBar")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(12, 0, 16, 0)
        layout.setSpacing(8)
        self.main_tabs = QTabBar()
        self.main_tabs.setObjectName("MainTabs")
        self.main_tabs.addTab("Nguồn")
        self.main_tabs.addTab("Edit video")
        self.project_name_label = QLabel()
        self.project_name_label.setObjectName("ProjectName")
        self.project_name_label.setMaximumWidth(560)
        self.project_name_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.main_tabs)
        layout.addStretch()
        log_button = QPushButton("Nhật ký")
        log_button.setObjectName("TabAction")
        log_button.clicked.connect(self.show_activity_log)
        layout.addWidget(log_button)
        layout.addWidget(self.project_name_label)
        return bar

    def _sidebar(self):
        panel = QFrame()
        panel.setObjectName("Sidebar")
        panel.setFixedWidth(220)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 20, 12, 18)
        layout.setSpacing(5)
        caption = QLabel("QUY TRÌNH")
        caption.setObjectName("Muted")
        caption.setStyleSheet("font-size: 11px; font-weight: 700; padding: 0 10px 8px;")
        layout.addWidget(caption)
        self.nav_buttons = []
        for index, step in enumerate(STEPS):
            button = QPushButton(f"{index + 1:02d}   {step}")
            button.setObjectName("NavButton")
            button.setCheckable(True)
            button.clicked.connect(lambda checked=False, i=index: self.select_step(i))
            layout.addWidget(button)
            self.nav_buttons.append(button)
        layout.addStretch()
        jobs = self._card()
        jobs_layout = QVBoxLayout(jobs)
        jobs_layout.addWidget(self._label("Job Center", "SectionTitle"))
        self.job_label = self._label("Không có tác vụ đang chạy", "Muted")
        self.job_label.setWordWrap(True)
        jobs_layout.addWidget(self.job_label)
        self.job_stage_label = self._label("Sẵn sàng", "Muted")
        jobs_layout.addWidget(self.job_stage_label)
        self.job_elapsed_label = self._label("", "Muted")
        jobs_layout.addWidget(self.job_elapsed_label)
        self.job_progress = QProgressBar()
        self.job_progress.setRange(0, 100)
        self.job_progress.hide()
        jobs_layout.addWidget(self.job_progress)
        self.cancel_job_button = QPushButton("Hủy tác vụ")
        self.cancel_job_button.setObjectName("Danger")
        self.cancel_job_button.clicked.connect(self.cancel_active_job)
        self.cancel_job_button.hide()
        jobs_layout.addWidget(self.cancel_job_button)
        layout.addWidget(jobs)
        self.nav_buttons[0].setChecked(True)
        return panel

    def _page_shell(self, title: str, subtitle: str, show_header: bool = False):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 8 if not show_header else 12, 24, 14)
        layout.setSpacing(9)
        if show_header:
            heading = QLabel(title)
            heading.setObjectName("Title")
            description = QLabel(subtitle)
            description.setObjectName("Muted")
            description.setWordWrap(True)
            layout.addWidget(heading)
            layout.addWidget(description)
        return page, layout

    def _source_page(self):
        page, layout = self._page_shell("Chọn nguồn video", "Tải từ nền tảng hoặc dùng video có sẵn trên máy. Hai nhánh sẽ đi vào cùng một pipeline xử lý.")
        page.setObjectName("SourcePage")
        layout.setContentsMargins(18, 8, 18, 10)
        layout.setSpacing(8)
        choices = QHBoxLayout()
        choices.setSpacing(8)
        self.drop_card = DropCard(self.pick_local_video)
        self.drop_card.setFixedHeight(168)
        choices.addWidget(self.drop_card, 1)

        url_card = self._card()
        url_card.setMinimumHeight(168)
        url_layout = QVBoxLayout(url_card)
        url_layout.setContentsMargins(14, 12, 14, 12)
        url_layout.setSpacing(4)
        url_layout.addWidget(self._label("Tải từ Douyin / Bilibili", "SectionTitle"))
        self.source_platform = QComboBox()
        self.source_platform.addItem("Tự động nhận diện", None)
        self.source_platform.addItem("Douyin", "douyin")
        self.source_platform.addItem("Bilibili", "bilibili")
        self.source_platform.currentIndexChanged.connect(self._source_platform_changed)
        self.source_quality = QComboBox()
        self.source_quality.addItem("Chất lượng tốt nhất đến 1080p", 1080)
        self.source_quality.addItem("Tiết kiệm dung lượng · đến 720p", 720)
        self.source_quality.addItem("Nhanh hơn · đến 480p", 480)
        self.source_quality.setToolTip("Nguồn không có đúng chất lượng sẽ tự dùng định dạng phù hợp nhất thấp hơn.")
        source_options = QHBoxLayout()
        source_options.setSpacing(5)
        source_options.addWidget(self.source_platform, 1)
        source_options.addWidget(self.source_quality, 1)
        url_layout.addLayout(source_options)
        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("https://www.douyin.com/video/…")
        url_layout.addWidget(self.url_input)
        self.cookie_controls = QWidget()
        cookie_controls_layout = QVBoxLayout(self.cookie_controls)
        cookie_controls_layout.setContentsMargins(0, 0, 0, 0)
        cookie_controls_layout.setSpacing(6)
        self.cookie_browser = QComboBox()
        self.cookie_browser.addItem("Không dùng cookie", None)
        self.cookie_browser.addItem("Dùng cookie Microsoft Edge", "edge")
        self.cookie_browser.addItem("Dùng cookie Google Chrome", "chrome")
        self.cookie_browser.addItem("Dùng cookie Firefox", "firefox")
        cookie_controls_layout.addWidget(self.cookie_browser)
        cookie_row = QHBoxLayout()
        self.cookie_file_label = self._label("Chưa chọn cookies.txt", "Muted")
        choose_cookie = QPushButton("Chọn cookies.txt…")
        choose_cookie.setObjectName("Secondary")
        choose_cookie.clicked.connect(self.choose_cookie_file)
        export_cookie = QPushButton("Tạo từ browser")
        export_cookie.setObjectName("Secondary")
        export_cookie.clicked.connect(self.create_cookie_file_from_browser)
        cookie_row.addWidget(self.cookie_file_label, 1)
        cookie_row.addWidget(choose_cookie)
        cookie_row.addWidget(export_cookie)
        cookie_controls_layout.addLayout(cookie_row)
        url_layout.addWidget(self.cookie_controls)
        self.cookie_ready_widget = QWidget()
        ready_layout = QHBoxLayout(self.cookie_ready_widget)
        ready_layout.setContentsMargins(0, 0, 0, 0)
        self.cookie_ready_label = self._label("✓ Cookie Douyin đã sẵn sàng", "Badge")
        change_cookie = QPushButton("Thay cookie")
        change_cookie.setObjectName("Secondary")
        change_cookie.clicked.connect(self.show_cookie_controls)
        ready_layout.addWidget(self.cookie_ready_label)
        ready_layout.addStretch()
        ready_layout.addWidget(change_cookie)
        url_layout.addWidget(self.cookie_ready_widget)
        self.source_check_button = QPushButton("Kiểm tra & tải video")
        self.source_check_button.setObjectName("Primary")
        self.source_check_button.clicked.connect(self.check_url)
        url_layout.addWidget(self.source_check_button)
        self.source_info_card = QFrame()
        self.source_info_card.setObjectName("Card")
        source_info_layout = QVBoxLayout(self.source_info_card)
        source_info_layout.setContentsMargins(14, 12, 14, 12)
        self.source_info_title = QLabel()
        self.source_info_title.setWordWrap(True)
        self.source_info_title.setStyleSheet("font-weight: 600; color: #f0f4ff;")
        self.source_info_details = self._label("", "Muted")
        self.source_download_button = QPushButton("Tải video")
        self.source_download_button.setObjectName("Primary")
        self.source_download_button.clicked.connect(self.confirm_source_download)
        source_info_layout.addWidget(self.source_info_title)
        source_info_layout.addWidget(self.source_info_details)
        source_info_layout.addWidget(self.source_download_button)
        self.source_info_card.hide()
        url_layout.addWidget(self.source_info_card)
        self._sync_cookie_controls()
        choices.addWidget(url_card, 1)
        layout.addLayout(choices)

        self.discovery_card = self._card()
        discovery_layout = QVBoxLayout(self.discovery_card)
        discovery_layout.setContentsMargins(12, 8, 12, 8)
        discovery_layout.setSpacing(4)
        discovery_header = QHBoxLayout()
        self.discovery_title = self._label("Khám phá Douyin", "SectionTitle")
        self.discovery_hint = self._label("", "Muted")
        self.discovery_hint.hide()
        discovery_header.addWidget(self.discovery_title)
        discovery_header.addStretch()
        self.discovery_hot_button = QPushButton("Lấy hot search")
        self.discovery_hot_button.setObjectName("Secondary")
        self.discovery_hot_button.clicked.connect(self.start_hot_discovery)
        discovery_header.addWidget(self.discovery_hot_button)
        self.discovery_use_button = QPushButton("Dùng kết quả")
        self.discovery_use_button.setObjectName("Secondary")
        self.discovery_use_button.clicked.connect(self.use_selected_discovery_item)
        discovery_header.addWidget(self.discovery_use_button)
        discovery_layout.addLayout(discovery_header)
        discovery_controls = QHBoxLayout()
        self.discovery_query = QLineEdit()
        self.discovery_query.setPlaceholderText("Từ khóa Douyin, ví dụ: mèo, phim ngắn…")
        self.discovery_query.returnPressed.connect(self.start_search_discovery)
        self.discovery_sort = QComboBox()
        self.discovery_sort.addItem("Tổng hợp", 0)
        self.discovery_sort.addItem("Nhiều lượt thích", 1)
        self.discovery_sort.addItem("Mới nhất", 2)
        self.discovery_period = QComboBox()
        self.discovery_period.addItem("Mọi thời điểm", 0)
        self.discovery_period.addItem("24 giờ", 1)
        self.discovery_period.addItem("7 ngày", 7)
        self.discovery_period.addItem("6 tháng", 182)
        self.discovery_limit = QSpinBox()
        self.discovery_limit.setRange(5, 50)
        self.discovery_limit.setValue(20)
        self.discovery_limit.setPrefix("Tối đa ")
        self.discovery_search_button = QPushButton("Tìm video")
        self.discovery_search_button.setObjectName("Primary")
        self.discovery_search_button.clicked.connect(self.start_search_discovery)
        discovery_controls.addWidget(self.discovery_query, 3)
        discovery_controls.addWidget(self.discovery_sort)
        discovery_controls.addWidget(self.discovery_period)
        discovery_controls.addWidget(self.discovery_limit)
        discovery_controls.addWidget(self.discovery_search_button)
        discovery_layout.addLayout(discovery_controls)
        self.discovery_table = QTableWidget(0, 5)
        self.discovery_table.setHorizontalHeaderLabels(["Tiêu đề / từ khóa", "Tác giả", "Lượt thích / độ nóng", "Đăng lúc", "Liên kết"])
        self.discovery_table.horizontalHeader().setStretchLastSection(True)
        self.discovery_table.verticalHeader().setVisible(False)
        self.discovery_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.discovery_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.discovery_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.discovery_table.setMinimumHeight(160)
        self.discovery_table.cellDoubleClicked.connect(self.use_selected_discovery_item)
        discovery_layout.addWidget(self.discovery_table, 1)
        self.discovery_status = self._label("", "Muted")
        self.discovery_status.hide()
        self.discovery_items = []
        layout.addWidget(self.discovery_card, 1)

        queue_card = self._card()
        queue_card.setMaximumHeight(124)
        queue_layout = QVBoxLayout(queue_card)
        queue_layout.setContentsMargins(12, 8, 12, 8)
        queue_layout.setSpacing(4)
        queue_header = QHBoxLayout()
        queue_header.addWidget(self._label("Hàng đợi", "SectionTitle"))
        self.queue_status = self._label("0 chờ · 0 hoàn tất", "Muted")
        queue_header.addWidget(self.queue_status, 1)
        enqueue = QPushButton("+ Thêm URL hiện tại")
        enqueue.setObjectName("Secondary")
        enqueue.clicked.connect(self.enqueue_source_url)
        start_queue = QPushButton("Chạy hàng đợi")
        start_queue.setObjectName("Primary")
        start_queue.clicked.connect(self.start_download_queue)
        remove_queue = QPushButton("Bỏ mục chọn")
        remove_queue.setObjectName("Secondary")
        remove_queue.clicked.connect(self.remove_selected_queue_item)
        queue_header.addWidget(enqueue)
        queue_header.addWidget(start_queue)
        queue_header.addWidget(remove_queue)
        queue_layout.addLayout(queue_header)
        self.queue_table = QTableWidget(0, 4)
        self.queue_table.setHorizontalHeaderLabels(["Nguồn", "Nền tảng", "Trạng thái", "Kết quả"])
        self.queue_table.horizontalHeader().setStretchLastSection(True)
        self.queue_table.verticalHeader().setVisible(False)
        self.queue_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.queue_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.queue_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.queue_table.setMaximumHeight(76)
        queue_layout.addWidget(self.queue_table)
        layout.addWidget(queue_card)

        self.media_card = self._card()
        media_layout = QVBoxLayout(self.media_card)
        media_layout.setContentsMargins(20, 18, 20, 18)
        row = QHBoxLayout()
        row.addWidget(self._label("Video đã chọn", "SectionTitle"))
        row.addStretch()
        change = QPushButton("Thay video")
        change.setObjectName("Secondary")
        change.clicked.connect(self.pick_local_video)
        row.addWidget(change)
        media_layout.addLayout(row)
        self.media_name = QLabel("Chưa có video")
        self.media_name.setStyleSheet("font-size: 16px; font-weight: 600;")
        self.media_path = self._label("", "Muted")
        self.media_path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        media_layout.addWidget(self.media_name)
        media_layout.addWidget(self.media_path)
        self.metadata = QTableWidget(0, 2)
        self.metadata.setHorizontalHeaderLabels(["Thuộc tính", "Giá trị"])
        self.metadata.horizontalHeader().setStretchLastSection(True)
        self.metadata.verticalHeader().setVisible(False)
        self.metadata.setMaximumHeight(190)
        media_layout.addWidget(self.metadata)
        media_actions = QHBoxLayout()
        proxy_button = QPushButton("Tạo proxy xem trước")
        proxy_button.setObjectName("Secondary")
        proxy_button.clicked.connect(self.start_proxy_job)
        audio_button = QPushButton("Tách audio 16 kHz")
        audio_button.setObjectName("Secondary")
        audio_button.clicked.connect(self.start_audio_job)
        media_actions.addWidget(proxy_button)
        media_actions.addWidget(audio_button)
        media_actions.addStretch()
        media_layout.addLayout(media_actions)
        self.rights = QCheckBox("Tôi xác nhận có quyền tải, chỉnh sửa và xuất bản nội dung này")
        self.rights.toggled.connect(self._rights_changed)
        media_layout.addWidget(self.rights)
        self.rights_note = QLineEdit()
        self.rights_note.setPlaceholderText("Ghi chú quyền sử dụng / nguồn được cấp phép (tùy chọn)")
        self.rights_note.setToolTip("Lưu cùng dự án để đối chiếu khi xuất bản.")
        media_layout.addWidget(self.rights_note)
        self.media_card.hide()
        layout.addWidget(self.media_card)
        layout.addStretch()
        return page

    def _preview_panel(self):
        card = self._card()
        card.setMinimumWidth(360)
        card.setMinimumHeight(260)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 14, 14, 14)
        self.preview_status = self._label("Chưa có video để xem trước", "Muted")
        layout.addWidget(self.preview_status)
        self.preview_stage = QFrame()
        self.preview_stage.setStyleSheet("background: #05070d; border-radius: 8px;")
        stage_layout = QVBoxLayout(self.preview_stage)
        stage_layout.setContentsMargins(0, 0, 0, 0)
        self.video_widget = QVideoWidget()
        self.video_widget.setMinimumSize(320, 170)
        self.video_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.video_widget.setStyleSheet("background: #05070d; border-radius: 8px;")
        self.player.setVideoOutput(self.video_widget)
        stage_layout.addWidget(self.video_widget)
        self.subtitle_overlay = SubtitleOverlay(self.preview_stage)
        self.subtitle_overlay.move(40, 120)
        self.logo_overlay = LogoOverlay(self.preview_stage)
        self.logo_overlay.move(24, 24)
        self.logo_overlay.changed.connect(self._logo_overlay_changed)
        self.logo_overlay.select_requested.connect(self.choose_logo_asset)
        layout.addWidget(self.preview_stage, 1)
        controls = QHBoxLayout()
        play = QPushButton("▶  Phát / Dừng")
        play.setObjectName("Secondary")
        play.clicked.connect(self.toggle_play)
        self.position_slider = QSlider(Qt.Orientation.Horizontal)
        self.position_slider.sliderMoved.connect(self.player.setPosition)
        self.time_label = self._label("00:00 / 00:00", "Muted")
        controls.addWidget(play)
        controls.addWidget(self.position_slider, 1)
        controls.addWidget(self.time_label)
        layout.addLayout(controls)
        return card

    def _job_center_card(self):
        jobs = self._card()
        jobs_layout = QVBoxLayout(jobs)
        jobs_layout.setContentsMargins(12, 10, 12, 10)
        jobs_layout.setSpacing(5)
        jobs_layout.addWidget(self._label("Job Center", "SectionTitle"))
        self.job_label = self._label("Không có tác vụ đang chạy", "Muted")
        self.job_stage_label = self._label("Sẵn sàng", "Muted")
        self.job_elapsed_label = self._label("", "Muted")
        self.job_progress = QProgressBar()
        self.job_progress.setRange(0, 100)
        self.job_progress.hide()
        self.cancel_job_button = QPushButton("Hủy tác vụ")
        self.cancel_job_button.setObjectName("Danger")
        self.cancel_job_button.clicked.connect(self.cancel_active_job)
        self.cancel_job_button.hide()
        for item in (self.job_label, self.job_stage_label, self.job_elapsed_label, self.job_progress, self.cancel_job_button):
            jobs_layout.addWidget(item)
        return jobs

    def _tool_tab(self):
        scroll = QScrollArea()
        scroll.setObjectName("ToolScroll")
        scroll.setWidgetResizable(True)
        content = QWidget()
        content.setObjectName("ToolTabContent")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)
        scroll.setWidget(content)
        return scroll, layout

    def _editor_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(14, 10, 14, 14)
        layout.setSpacing(8)
        vertical = QSplitter(Qt.Orientation.Vertical)
        vertical.setChildrenCollapsible(False)
        top = QSplitter(Qt.Orientation.Horizontal)
        top.setChildrenCollapsible(False)
        top.addWidget(self._preview_panel())

        tools = QWidget()
        tools_layout = QVBoxLayout(tools)
        tools_layout.setContentsMargins(0, 0, 0, 0)
        tools_layout.setSpacing(8)
        tool_tabs = QTabWidget()
        tool_tabs.setObjectName("ToolTabs")
        tools_layout.addWidget(tool_tabs, 1)
        self.hidden_job_center = self._job_center_card()
        self.hidden_job_center.hide()
        top.addWidget(tools)
        top.setStretchFactor(0, 1)
        top.setStretchFactor(1, 1)
        top.setSizes([650, 650])
        vertical.addWidget(top)

        speech, form = self._tool_tab()
        self.speech_source = QComboBox(); self.speech_source.addItems(["Tự động: ưu tiên subtitle có sẵn", "Nhận dạng từ audio", "Import SRT/VTT/ASS"])
        self.source_language = QComboBox(); self.source_language.addItems(["Tự động nhận diện", "Tiếng Trung", "Tiếng Việt", "Tiếng Anh"])
        self.stt_model = QComboBox(); self.stt_model.addItem("Small · cân bằng (đã cài)", "small")
        self.performance_profile = QComboBox()
        self.performance_profile.addItem("Máy yếu · 8 GB RAM (khuyến nghị)", "weak")
        self.performance_profile.addItem("Cân bằng", "balanced")
        self.performance_profile.addItem("Chất lượng", "quality")
        self.performance_profile.currentIndexChanged.connect(self._performance_profile_changed)
        self.speech_advanced = QWidget()
        speech_advanced_form = QVBoxLayout(self.speech_advanced)
        speech_advanced_form.setContentsMargins(0, 0, 0, 0)
        speech_advanced_form.setSpacing(6)
        for label, widget in (("Cách lấy lời thoại", self.speech_source), ("Ngôn ngữ nguồn", self.source_language), ("Model STT local", self.stt_model), ("Cấu hình máy", self.performance_profile)):
            speech_advanced_form.addWidget(self._label(label, "Muted")); speech_advanced_form.addWidget(widget)
        self.model_status = self._label("STT: faster-whisper small · CPU int8 · Offline", "Muted")
        speech_advanced_form.addWidget(self.model_status)
        form.addWidget(self.speech_advanced)
        self.subtitles_enabled = QCheckBox(); self.subtitles_enabled.setChecked(True); self.subtitles_enabled.hide()
        self.subtitle_style = QComboBox(); self.subtitle_style.addItems(["Trắng viền đen", "Vàng nổi bật", "Nền đen mờ", "Song ngữ", "Tùy chỉnh"])
        self.subtitle_position = QComboBox(); self.subtitle_position.addItems(["Dưới", "Giữa", "Trên", "Tự chọn vị trí"])
        self.subtitle_position.currentTextChanged.connect(self._toggle_subtitle_overlay)
        self.subtitle_old_mode = QComboBox(); self.subtitle_old_mode.addItems(["Không che phụ đề cũ", "Mask nền", "Làm mờ"])
        for label, widget in (("Kiểu phụ đề", self.subtitle_style), ("Vị trí phụ đề", self.subtitle_position)):
            form.addWidget(self._label(label, "Muted")); form.addWidget(widget)
        self.old_subtitle_options = QWidget()
        old_subtitle_form = QVBoxLayout(self.old_subtitle_options)
        old_subtitle_form.setContentsMargins(0, 0, 0, 0)
        old_subtitle_form.setSpacing(4)
        old_subtitle_form.addWidget(self._label("Cách xử lý", "Muted")); old_subtitle_form.addWidget(self.subtitle_old_mode)
        form.addWidget(self.old_subtitle_options)
        create_subtitles = QPushButton("Tạo phụ đề")
        create_subtitles.setObjectName("Primary")
        create_subtitles.clicked.connect(self.start_subtitle_pipeline)
        form.addStretch()

        translation, form = self._tool_tab()
        self.target_language = QComboBox(); self.target_language.addItems(["Tiếng Việt", "Tiếng Anh"])
        self.processing_mode = QComboBox(); self.processing_mode.addItems(["Offline", "Tiết kiệm", "Cân bằng", "Chất lượng cao", "Tùy chỉnh"]); self.processing_mode.currentTextChanged.connect(self._mode_changed)
        self.processing_mode.setToolTip("Tất cả chế độ đều dịch local. Chế độ cao dùng beam search lớn hơn, chậm hơn nhưng thường mượt hơn.")
        form.addWidget(self._label("Ngôn ngữ đích", "Muted")); form.addWidget(self.target_language)
        self.translation_advanced = QWidget()
        translation_advanced_form = QVBoxLayout(self.translation_advanced)
        translation_advanced_form.setContentsMargins(0, 0, 0, 0)
        translation_advanced_form.setSpacing(6)
        for label, widget in (("Chế độ xử lý", self.processing_mode),):
            translation_advanced_form.addWidget(self._label(label, "Muted")); translation_advanced_form.addWidget(widget)
        form.addWidget(self.translation_advanced)
        form.addStretch()

        subtitle_voice, form = self._tool_tab()
        self.dubbing_enabled = QCheckBox()
        self.dubbing_enabled.setChecked(False)
        self.dubbing_enabled.hide()
        self.tts_voice = QComboBox()
        for label, voice_id in list_piper_vietnamese_voices():
            self.tts_voice.addItem(label, voice_id)
        try: voices = list_sapi_voices()
        except TtsError: voices = []
        for item in voices: self.tts_voice.addItem(f"{item.name} · {item.culture} · {item.gender}", item.name)
        form.addWidget(self._label("Giọng đọc", "Muted")); form.addWidget(self.tts_voice)
        self.tts_style = QComboBox()
        self.tts_style.addItem("Tự nhiên · gom câu liền nhau", "natural")
        self.tts_style.addItem("Kể chuyện · cụm dài, nghỉ mềm", "story")
        self.tts_style.addItem("Nhanh gọn · cụm ngắn", "compact")
        self.tts_style.setToolTip("Chỉ thay cách ghép cue cho giọng đọc; bảng phụ đề và timestamp vẫn giữ nguyên.")
        form.addWidget(self._label("Nhịp đọc", "Muted")); form.addWidget(self.tts_style)
        form.addStretch()

        edit, form = self._tool_tab()
        self.edit_controls = {}
        for title, values in (("Tỷ lệ khung hình", ["Giữ nguyên", "16:9", "9:16", "1:1"]), ("Khung / nền", ["Không", "Nền mờ", "Khung sáng", "Khung tối", "Tùy chỉnh"]), ("Màu sắc", ["Gốc", "Tự cân bằng", "Sáng", "Ấm", "Lạnh"])):
            combo = QComboBox(); combo.addItems(values); self.edit_controls[title] = combo; form.addWidget(self._label(title, "Muted")); form.addWidget(combo)
        self.edit_speed = QDoubleSpinBox()
        self.edit_speed.setRange(0.5, 2.0)
        self.edit_speed.setSingleStep(0.05)
        self.edit_speed.setDecimals(2)
        self.edit_speed.setValue(1.0)
        self.edit_speed.setSuffix(" ×")
        self.edit_controls["Tốc độ"] = self.edit_speed
        form.insertWidget(2, self.edit_speed)
        form.insertWidget(2, self._label("Tốc độ", "Muted"))
        self.edit_old_subtitle_mode = QComboBox(); self.edit_old_subtitle_mode.addItems(["Không che phụ đề cũ", "Mask nền", "Làm mờ"])
        self.edit_audio_mode = QComboBox(); self.edit_audio_mode.addItems([
            "Giữ âm thanh gốc", "Xóa âm thanh", "Thay bằng audio đã chọn",
        ])
        self.edit_audio_mode.currentTextChanged.connect(self._sync_replacement_audio_controls)
        form.addWidget(self._label("Âm thanh", "Muted")); form.addWidget(self.edit_audio_mode)
        self.replacement_audio_options = QWidget()
        replacement_layout = QVBoxLayout(self.replacement_audio_options)
        replacement_layout.setContentsMargins(0, 2, 0, 0)
        replacement_layout.setSpacing(3)
        replacement_row = QHBoxLayout()
        self.replacement_audio_label = self._label("Chưa chọn audio", "Muted")
        self.replacement_audio_label.setToolTip("Chọn nhạc hoặc audio thay thế")
        choose_audio = QPushButton("Chọn audio")
        choose_audio.setObjectName("Secondary")
        choose_audio.clicked.connect(self.choose_replacement_audio)
        replacement_row.addWidget(self.replacement_audio_label, 1)
        replacement_row.addWidget(choose_audio)
        self.replacement_audio_fit = QComboBox()
        self.replacement_audio_fit.addItems(["Cắt cuối", "Lặp nhạc"])
        replacement_layout.addLayout(replacement_row)
        replacement_layout.addWidget(self.replacement_audio_fit)
        form.addWidget(self.replacement_audio_options)
        self._sync_replacement_audio_controls(self.edit_audio_mode.currentText())

        form.addStretch()

        export, form = self._tool_tab()
        self.export_output_checks = {}
        for key, label in (("full", "Video hoàn chỉnh"), ("short", "Video ngắn 50–300 giây"), ("content", "Nội dung đăng bài (.md)")):
            check = QCheckBox(label); check.setChecked(True); self.export_output_checks[key] = check; form.addWidget(check)
        self.short_duration = QSpinBox(); self.short_duration.setRange(50, 300); self.short_duration.setValue(90); self.short_duration.setSuffix(" giây")
        self.short_ratio = QComboBox(); self.short_ratio.addItems(["9:16", "1:1", "16:9"])
        self.export_preset = QComboBox()
        self.export_preset.addItem("TikTok / Reels · 9:16", "reels")
        self.export_preset.addItem("YouTube · 16:9", "youtube")
        self.export_preset.addItem("Facebook feed · 1:1", "facebook")
        self.export_preset.currentIndexChanged.connect(self._apply_export_preset)
        form.addWidget(self._label("Preset xuất", "Muted")); form.addWidget(self.export_preset)
        form.addWidget(self._label("Độ dài video ngắn", "Muted")); form.addWidget(self.short_duration); form.addWidget(self._label("Tỷ lệ video ngắn", "Muted")); form.addWidget(self.short_ratio)
        self.quality_items = self._label("Chạy Quality Gate trước khi xuất.", "Muted"); form.addWidget(self.quality_items)
        quality = QPushButton("Chạy Quality Gate"); quality.setObjectName("Secondary"); quality.clicked.connect(self.run_quality_gate); form.addWidget(quality)
        export_button = QPushButton("Xuất gói video"); export_button.setObjectName("Primary"); export_button.clicked.connect(self.start_export_job); form.addWidget(export_button)
        form.addStretch()

        # One outer scroll area: the previous nested scroll areas are unwrapped into a stable two-column editor.
        edit_workspace, edit_workspace_layout = self._tool_tab()
        left_column = QWidget()
        left_layout = QVBoxLayout(left_column)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(3)
        right_column = QWidget()
        right_layout = QVBoxLayout(right_column)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(3)

        def compact_card(content):
            content_layout = content.layout()
            if content_layout:
                content_layout.setContentsMargins(8, 6, 8, 6)
                content_layout.setSpacing(4)
            card = QFrame()
            card.setObjectName("CompactEditorCard")
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(0, 0, 0, 0)
            card_layout.addWidget(content)
            return card

        for content in (edit.takeWidget(), translation.takeWidget()):
            left_layout.addWidget(compact_card(content))
        for content in (subtitle_voice.takeWidget(), speech.takeWidget()):
            right_layout.addWidget(compact_card(content))
        editor_columns = QHBoxLayout()
        editor_columns.setContentsMargins(0, 0, 0, 0)
        editor_columns.setSpacing(12)
        editor_columns.addWidget(left_column, 1)
        editor_columns.addWidget(right_column, 1)
        edit_workspace_layout.addLayout(editor_columns)
        create_subtitles.hide()
        run_pipeline = QPushButton("Tạo phụ đề & lồng tiếng")
        run_pipeline.setObjectName("Primary")
        run_pipeline.clicked.connect(self.start_subtitle_pipeline)
        edit_workspace_layout.addWidget(run_pipeline)
        tool_tabs.addTab(edit_workspace, "Biên tập")
        tool_tabs.addTab(export, "Xuất")

        tab_actions = QWidget()
        tab_actions_layout = QHBoxLayout(tab_actions)
        tab_actions_layout.setContentsMargins(0, 0, 4, 0)
        tab_actions_layout.setSpacing(4)
        for label, callback in (
            ("Import SRT", self.import_srt),
            ("Lưu SRT đã dịch", self.export_srt),
            ("Kiểm tra dịch", self.check_translation),
            ("Chèn logo", self.open_logo_tool),
        ):
            button = QPushButton(label)
            button.setObjectName("TabAction")
            button.clicked.connect(callback)
            tab_actions_layout.addWidget(button)
        tool_tabs.setCornerWidget(tab_actions, Qt.Corner.TopRightCorner)

        timeline = self._card()
        timeline_layout = QVBoxLayout(timeline)
        timeline_layout.setContentsMargins(10, 8, 10, 8)
        self.subtitle_table = QTableWidget(0, 6)
        self.subtitle_table.setHorizontalHeaderLabels(["#", "Bắt đầu", "Kết thúc", "Lời gốc", "Tiếng Việt", "Tiếng Anh"])
        # Keep the three language columns equally readable.  The timestamp
        # columns stay compact, while all text columns share the remaining width.
        subtitle_header = self.subtitle_table.horizontalHeader()
        subtitle_header.setStretchLastSection(False)
        for column, width in ((0, 48), (1, 96), (2, 96)):
            subtitle_header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
            self.subtitle_table.setColumnWidth(column, width)
        for column in (3, 4, 5):
            subtitle_header.setSectionResizeMode(column, QHeaderView.ResizeMode.Stretch)
        self.subtitle_table.verticalHeader().setVisible(False)
        self.subtitle_table.setWordWrap(False)
        self.subtitle_table.itemChanged.connect(self._subtitle_table_changed)
        timeline_layout.addWidget(self.subtitle_table)
        self.subtitle_summary = self._label("Chưa có cue. Import SRT hoặc phân tích lời thoại.", "Muted"); timeline_layout.addWidget(self.subtitle_summary)
        vertical.addWidget(timeline)
        vertical.setStretchFactor(0, 3); vertical.setStretchFactor(1, 2); vertical.setSizes([480, 260])
        layout.addWidget(vertical)
        return page

    def _speech_page(self):
        page, layout = self._page_shell(
            "Lời thoại",
            "Chọn track âm thanh hoặc phụ đề có sẵn. Chỉ chạy nhận dạng giọng nói khi thực sự cần.",
            show_header=False,
        )
        vertical_splitter = QSplitter(Qt.Orientation.Vertical)
        vertical_splitter.setChildrenCollapsible(False)
        self.speech_splitter = vertical_splitter
        workspace = QSplitter(Qt.Orientation.Horizontal)
        self.speech_workspace = workspace
        workspace.setChildrenCollapsible(False)
        workspace.setMinimumHeight(310)
        workspace.addWidget(self._preview_panel())
        settings = self._settings_card("Nguồn lời thoại")
        settings.setMinimumWidth(260)
        form = settings.layout()
        form.setContentsMargins(14, 12, 14, 12)
        form.setSpacing(5)
        self.speech_source = QComboBox()
        self.speech_source.addItems(["Tự động: ưu tiên subtitle có sẵn", "Nhận dạng từ audio", "Import SRT/VTT/ASS"])
        form.addWidget(self._label("Cách lấy lời thoại", "Muted"))
        form.addWidget(self.speech_source)
        self.source_language = QComboBox()
        self.source_language.addItems(["Tự động nhận diện", "Tiếng Trung", "Tiếng Việt", "Tiếng Anh"])
        form.addWidget(self._label("Ngôn ngữ nguồn", "Muted"))
        form.addWidget(self.source_language)
        self.stt_model = QComboBox()
        self.stt_model.addItem("Small · cân bằng (đã cài)", "small")
        form.addWidget(self._label("Model STT local", "Muted"))
        form.addWidget(self.stt_model)
        mode_hint = self._label("Offline: ưu tiên model trên máy. Kết quả được cache theo từng đoạn 10–15 phút.", "Muted")
        mode_hint.setWordWrap(True)
        mode_hint.setMaximumHeight(34)
        form.addWidget(mode_hint)
        run_button = QPushButton("Phân tích lời thoại")
        run_button.setObjectName("Primary")
        run_button.clicked.connect(self.start_stt_job)
        form.addWidget(run_button)
        form.addStretch()
        workspace.addWidget(settings)
        workspace.setStretchFactor(0, 2)
        workspace.setStretchFactor(1, 1)
        workspace.setSizes([700, 340])
        vertical_splitter.addWidget(workspace)

        subtitle_card = self._card()
        self.subtitle_card = subtitle_card
        subtitle_card.setMinimumHeight(130)
        subtitle_layout = QVBoxLayout(subtitle_card)
        subtitle_header = QHBoxLayout()
        subtitle_header.addWidget(self._label("Timeline lời thoại / phụ đề", "SectionTitle"))
        subtitle_header.addStretch()
        import_srt = QPushButton("Import SRT")
        import_srt.setObjectName("Secondary")
        import_srt.clicked.connect(self.import_srt)
        export_srt = QPushButton("Xuất SRT")
        export_srt.setObjectName("Secondary")
        export_srt.clicked.connect(self.export_srt)
        add_cue = QPushButton("+ Thêm cue")
        add_cue.setObjectName("Secondary")
        add_cue.clicked.connect(self.add_subtitle_cue)
        subtitle_header.addWidget(import_srt)
        subtitle_header.addWidget(export_srt)
        subtitle_header.addWidget(add_cue)
        subtitle_layout.addLayout(subtitle_header)
        self.subtitle_table = QTableWidget(0, 4)
        self.subtitle_table.setHorizontalHeaderLabels(["#", "Bắt đầu", "Kết thúc", "Nội dung"])
        self.subtitle_table.horizontalHeader().setStretchLastSection(True)
        self.subtitle_table.verticalHeader().setVisible(False)
        self.subtitle_table.itemChanged.connect(self._subtitle_table_changed)
        subtitle_layout.addWidget(self.subtitle_table)
        self.subtitle_summary = self._label("Chưa có cue. Import SRT hoặc thêm thủ công.", "Muted")
        subtitle_layout.addWidget(self.subtitle_summary)
        vertical_splitter.addWidget(subtitle_card)
        vertical_splitter.setStretchFactor(0, 3)
        vertical_splitter.setStretchFactor(1, 2)
        vertical_splitter.setSizes([320, 170])
        layout.addWidget(vertical_splitter, 1)
        return page

    def _translation_page(self):
        page, layout = self._page_shell("Dịch", "Dịch theo cue, giữ timestamp và chỉ gửi những câu chưa có trong bộ nhớ dịch.")
        columns = QHBoxLayout()
        language_card = self._settings_card("Thiết lập bản dịch")
        language_form = language_card.layout()
        glossary_card = self._settings_card("Thuật ngữ & tạo bản dịch")
        glossary_form = glossary_card.layout()
        self.target_language = QComboBox()
        self.target_language.addItems(["Tiếng Việt", "Tiếng Anh"])
        self.processing_mode = QComboBox()
        self.processing_mode.addItems(["Offline", "Tiết kiệm", "Cân bằng", "Chất lượng cao", "Tùy chỉnh"])
        self.processing_mode.currentTextChanged.connect(self._mode_changed)
        language_form.addWidget(self._label("Ngôn ngữ đích", "Muted"))
        language_form.addWidget(self.target_language)
        language_form.addWidget(self._label("Chế độ xử lý", "Muted"))
        language_form.addWidget(self.processing_mode)
        cost = self._label("Ước tính hiện tại: 0 token · 0 phút cloud · 0 ₫", "Badge")
        language_form.addWidget(cost)
        language_form.addStretch()
        glossary = QLineEdit()
        self.translation_glossary = glossary
        glossary.setPlaceholderText("Tên riêng và thuật ngữ, phân cách bằng dấu phẩy")
        glossary_form.addWidget(self._label("Glossary dự án", "Muted"))
        glossary_form.addWidget(glossary)
        button = QPushButton("Tạo bản dịch nháp")
        button.setObjectName("Primary")
        button.clicked.connect(self.start_translation_job)
        glossary_form.addWidget(button)
        glossary_form.addStretch()
        columns.addWidget(language_card)
        columns.addWidget(glossary_card)
        layout.addLayout(columns)
        translation_card = self._card()
        translation_layout = QVBoxLayout(translation_card)
        translation_header = QHBoxLayout()
        translation_header.addWidget(self._label("Bản dịch theo timeline", "SectionTitle"))
        translation_header.addStretch()
        self.translation_status = self._label("Chưa có bản dịch", "Muted")
        translation_header.addWidget(self.translation_status)
        translation_layout.addLayout(translation_header)
        self.translation_table = QTableWidget(0, 4)
        self.translation_table.setHorizontalHeaderLabels(["#", "Thời gian", "Câu nguồn", "Bản dịch"])
        self.translation_table.horizontalHeader().setStretchLastSection(True)
        self.translation_table.verticalHeader().setVisible(False)
        self.translation_table.itemChanged.connect(self._translation_table_changed)
        translation_layout.addWidget(self.translation_table)
        layout.addWidget(translation_card, 1)
        return page

    def _subtitle_voice_page(self):
        page, layout = self._page_shell("Phụ đề & Giọng", "Tạo phụ đề có thể di chuyển và lồng tiếng Việt/Anh mà không phải render lại các bước trước.")
        columns = QHBoxLayout()
        subtitle = self._settings_card("Phụ đề")
        form = subtitle.layout()
        self.subtitles_enabled = QCheckBox("Bật phụ đề")
        self.subtitles_enabled.setChecked(True)
        self.subtitle_style = QComboBox()
        self.subtitle_style.addItems(["Trắng viền đen", "Vàng nổi bật", "Nền đen mờ", "Song ngữ", "Tùy chỉnh"])
        self.subtitle_position = QComboBox()
        self.subtitle_position.addItems(["Dưới", "Giữa", "Trên", "Kéo trực tiếp trên preview"])
        form.addWidget(self.subtitles_enabled)
        form.addWidget(self._label("Preset", "Muted"))
        form.addWidget(self.subtitle_style)
        form.addWidget(self._label("Vị trí", "Muted"))
        form.addWidget(self.subtitle_position)
        self.subtitle_old_mode = QComboBox()
        self.subtitle_old_mode.addItems(["Không che phụ đề cũ", "Mask nền", "Làm mờ"])
        form.addWidget(self._label("Vùng phụ đề cũ", "Muted"))
        form.addWidget(self.subtitle_old_mode)
        subtitle_preview = QPushButton("Tạo preview có phụ đề")
        subtitle_preview.setObjectName("Primary")
        subtitle_preview.clicked.connect(self.start_subtitle_preview_job)
        form.addWidget(subtitle_preview)
        form.addStretch()

        voice = self._settings_card("Lồng tiếng")
        voice_form = voice.layout()
        self.dubbing_enabled = QCheckBox("Bật lồng tiếng")
        self.tts_voice = QComboBox()
        if vietnamese_piper_model():
            self.tts_voice.addItem("Piper tiếng Việt · Vais1000 · Offline", PIPER_VI_ID)
        try:
            voices = list_sapi_voices()
        except TtsError:
            voices = []
        for item in voices:
            self.tts_voice.addItem(f"{item.name} · {item.culture} · {item.gender}", item.name)
        if not voices:
            self.tts_voice.addItem("Không có Windows Speech voice", "")
        voice_form.addWidget(self.dubbing_enabled)
        voice_form.addWidget(self._label("Giọng đọc", "Muted"))
        voice_form.addWidget(self.tts_voice)
        preview = QPushButton("Tạo preview lồng tiếng")
        preview.setObjectName("Primary")
        preview.clicked.connect(self.start_tts_job)
        voice_form.addWidget(preview)
        voice_form.addWidget(QCheckBox("Giữ nhạc nền và tự động ducking"))
        voice_form.addWidget(self._label("Piper tiếng Việt và Windows Speech tiếng Anh đều chạy offline, không dùng quota.", "Muted"))
        voice_form.addStretch()
        columns.addWidget(subtitle)
        columns.addWidget(voice)
        layout.addLayout(columns)
        layout.addStretch()
        return page

    def _edit_page(self):
        page, layout = self._page_shell("Biên tập", "Các thay đổi không phá hủy video gốc và sẽ được áp dụng trong lúc render.")
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)

        def compact(card):
            card_layout = card.layout()
            card_layout.setContentsMargins(14, 10, 14, 10)
            card_layout.setSpacing(6)
            return card

        options = [
            ("Tỷ lệ khung hình", ["Giữ nguyên", "16:9", "9:16", "1:1"]),
            ("Tốc độ", ["0.75×", "1.0×", "1.25×", "1.5×", "2.0×"]),
            ("Khung / nền", ["Không", "Nền mờ", "Khung sáng", "Khung tối", "Tùy chỉnh"]),
            ("Màu sắc", ["Gốc", "Tự cân bằng", "Sáng", "Ấm", "Lạnh"]),
        ]
        self.edit_controls = {}
        for i, (title, values) in enumerate(options):
            card = compact(self._settings_card(title))
            combo = QComboBox()
            combo.addItems(values)
            combo.setFixedHeight(30)
            self.edit_controls[title] = combo
            card.layout().addWidget(combo)
            grid.addWidget(card, i // 2, i % 2)
        layout.addLayout(grid)
        old_subtitle = compact(self._settings_card("Vùng phụ đề cũ"))
        self.edit_old_subtitle_mode = QComboBox()
        self.edit_old_subtitle_mode.addItems(["Không che phụ đề cũ", "Mask nền", "Làm mờ"])
        self.edit_old_subtitle_mode.setFixedHeight(30)
        old_subtitle.layout().addWidget(self.edit_old_subtitle_mode)
        grid.addWidget(old_subtitle, 2, 0)
        audio = compact(self._settings_card("Âm thanh"))
        self.edit_audio_mode = QComboBox()
        self.edit_audio_mode.addItems(["Giữ âm thanh gốc", "Xóa âm thanh"])
        self.edit_audio_mode.setFixedHeight(30)
        audio.layout().addWidget(self.edit_audio_mode)
        audio.layout().addWidget(self._label("Bản lồng tiếng đã tạo sẽ được dùng tự động khi bật lồng tiếng.", "Muted"))
        grid.addWidget(audio, 2, 1)
        notice = self._card()
        notice_layout = QHBoxLayout(notice)
        notice_layout.addWidget(self._label("ⓘ Các hiệu ứng phục vụ biên tập hợp pháp; ứng dụng không cam kết vượt Content ID hoặc né bản quyền.", "Muted"))
        layout.addWidget(notice)
        layout.addStretch()
        return page

    def _export_page(self):
        page, layout = self._page_shell("Xuất", "Kiểm tra chất lượng và tạo trọn bộ video đầy đủ, video ngắn cùng nội dung đăng bài.")
        outputs = self._card()
        output_layout = QVBoxLayout(outputs)
        output_layout.addWidget(self._label("Gói đầu ra", "SectionTitle"))
        self.export_output_checks = {}
        for key, label in (
            ("full", "full-video.mp4  ·  Video hoàn chỉnh"),
            ("short", "short-video.mp4  ·  Phiên bản Reels/Shorts"),
            ("content", "publish-content.md  ·  Tiêu đề, mô tả, hashtag và chapter"),
        ):
            check = QCheckBox(label)
            check.setChecked(True)
            self.export_output_checks[key] = check
            output_layout.addWidget(check)
        row = QHBoxLayout()
        self.short_duration = QSpinBox()
        self.short_duration.setRange(50, 300)
        self.short_duration.setValue(90)
        self.short_duration.setSuffix(" giây")
        self.short_ratio = QComboBox()
        self.short_ratio.addItems(["9:16", "1:1", "16:9"])
        row.addWidget(self._label("Độ dài video ngắn", "Muted"))
        row.addWidget(self.short_duration)
        row.addSpacing(20)
        row.addWidget(self._label("Tỷ lệ", "Muted"))
        row.addWidget(self.short_ratio)
        row.addStretch()
        output_layout.addLayout(row)
        layout.addWidget(outputs)

        quality = self._card()
        quality_layout = QVBoxLayout(quality)
        quality_layout.addWidget(self._label("Quality Gate", "SectionTitle"))
        self.quality_items = QLabel("○ Chưa kiểm tra media\n○ Chưa kiểm tra phụ đề\n○ Chưa kiểm tra âm thanh\n○ Chưa ước tính dung lượng")
        self.quality_items.setObjectName("Muted")
        quality_layout.addWidget(self.quality_items)
        check = QPushButton("Chạy kiểm tra trước xuất")
        check.setObjectName("Secondary")
        check.clicked.connect(self.run_quality_gate)
        quality_layout.addWidget(check, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(quality)
        export = QPushButton("Xuất 3 tệp")
        export.setObjectName("Primary")
        export.clicked.connect(self.start_export_job)
        layout.addWidget(export, alignment=Qt.AlignmentFlag.AlignRight)
        layout.addStretch()
        return page

    def _card(self):
        card = QFrame()
        card.setObjectName("Card")
        return card

    def _settings_card(self, title):
        card = self._card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)
        layout.addWidget(self._label(title, "SectionTitle"))
        return card

    @staticmethod
    def _label(text, object_name=""):
        label = QLabel(text)
        if object_name:
            label.setObjectName(object_name)
        label.setWordWrap(True)
        return label

    def select_step(self, index):
        if index > 0 and not self.project.asset.path and not self.project.asset.source_url:
            QMessageBox.information(self, "Chưa có video", "Hãy import video từ máy hoặc kiểm tra một liên kết trước.")
            index = 0
        tab_index = 0 if index == 0 else 1
        self.pages.setCurrentIndex(tab_index)
        self.main_tabs.setCurrentIndex(tab_index)

    def pick_local_video(self, path=None):
        if isinstance(path, bool):
            path = None
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Import video từ máy", "", VIDEO_FILTER)
        if not path:
            return
        source = Path(path)
        if not source.exists() or not source.is_file():
            QMessageBox.warning(self, "Không đọc được tệp", "Tệp đã chọn không tồn tại hoặc không thể truy cập.")
            return
        try:
            info = probe_media(source)
        except MediaEngineError as error:
            QMessageBox.critical(self, "Video không hợp lệ", str(error))
            return
        self.project.asset = MediaAsset(
            origin_type="local", path=str(source.resolve()), managed_copy=False,
            size_bytes=source.stat().st_size, suffix=source.suffix.lower(), duration_ms=info.duration_ms,
            width=info.width, height=info.height, frame_rate=info.frame_rate,
            video_codec=info.video_codec, audio_codec=info.audio_codec,
            audio_channels=info.audio_channels, sample_rate=info.sample_rate,
            container_format=info.container_format,
        )
        self.project.name = source.stem
        self.project.completed_steps = ["Nguồn"]
        self.current_media_path = str(source.resolve())
        self.player.setSource(QUrl.fromLocalFile(self.current_media_path))
        self._sync_from_project()
        self.job_label.setText("✓ Import local hoàn tất\n✓ PyAV/FFmpeg probe hoàn tất")
        self.statusBar().showMessage("Đã liên kết video local · Tệp gốc không bị thay đổi", 7000)
        QTimer.singleShot(0, lambda: self.select_step(1))

    def _start_discovery(self, operation: str):
        platform = self.source_platform.currentData() or "douyin"
        if platform == "douyin":
            self._set_cookie_platform("douyin")
        if self.active_worker and self.active_worker.isRunning():
            QMessageBox.information(self, "Đang có tác vụ", "Hãy chờ hoặc hủy tác vụ hiện tại trước.")
            return
        if platform == "douyin" and (not self.cookie_file_path or not Path(self.cookie_file_path).is_file()):
            self.show_cookie_controls()
            QMessageBox.information(
                self, "Cần cookie Douyin",
                "Khám phá Douyin cần cookies.txt đang còn hiệu lực. Cookie chỉ dùng cho phiên này và không lưu trong project.",
            )
            return
        keyword = self.discovery_query.text().strip()
        if operation == "search" and not keyword:
            QMessageBox.information(self, "Thiếu từ khóa", "Hãy nhập từ khóa trước khi tìm video.")
            return
        label = f"Lấy danh sách thịnh hành {platform.title()}" if operation == "hot" else f"Tìm {platform.title()}: {keyword}"
        job = JobRecord(kind="discovery", label=label, status="running")
        self.project.jobs.append(job)
        self.active_job = job
        worker = DiscoveryWorker(
            operation, self.cookie_file_path, self._artifact_directory(), keyword,
            self.discovery_limit.value(), int(self.discovery_sort.currentData() or 0),
            int(self.discovery_period.currentData() or 0), platform,
        )
        self.active_worker = worker
        worker.stage.connect(self._job_stage_changed)
        worker.completed.connect(self._discovery_completed)
        worker.failed.connect(self._job_failed)
        worker.finished.connect(self._worker_finished)
        self.discovery_hot_button.setEnabled(False)
        self.discovery_search_button.setEnabled(False)
        self._begin_job_display(label, "Đang chuẩn bị truy vấn dữ liệu công khai", determinate=False)
        self.cancel_job_button.setEnabled(True)
        self.cancel_job_button.show()
        worker.start()

    def start_hot_discovery(self):
        self._start_discovery("hot")

    def start_search_discovery(self):
        self._start_discovery("search")

    def _discovery_completed(self, snapshot: DiscoverySnapshot):
        self.discovery_items = snapshot.items
        self.discovery_table.setRowCount(len(snapshot.items))
        for row, item in enumerate(snapshot.items):
            values = [
                item.title, item.author, f"{item.likes:,}" if item.likes else item.hot_value,
                item.published_at, item.url,
            ]
            for column, value in enumerate(values):
                cell = QTableWidgetItem(value)
                cell.setToolTip(value)
                self.discovery_table.setItem(row, column, cell)
        if self.active_job:
            self.active_job.status = "completed"
            self.active_job.progress = 100
            self.active_job.output_path = str(snapshot.path)
        kind_text = "thịnh hành" if snapshot.kind == "hot_board" else "video"
        self.discovery_status.setText(f"Đã lưu {len(snapshot.items)} {kind_text} · {snapshot.path.name}")
        self.job_label.setText(f"✓ {self.active_job.label if self.active_job else 'Khám phá nguồn'} hoàn tất")
        self._end_job_display("success", f"Đã lưu snapshot JSONL: {snapshot.path.name}")
        self.cancel_job_button.hide()
        self.discovery_hot_button.setEnabled(True)
        self.discovery_search_button.setEnabled(True)

    def use_selected_discovery_item(self, *_args):
        row = self.discovery_table.currentRow()
        if row < 0 or row >= len(self.discovery_items):
            QMessageBox.information(self, "Chưa chọn kết quả", "Hãy chọn một dòng trong danh sách trước.")
            return
        item = self.discovery_items[row]
        if item.kind == "hot":
            self.discovery_query.setText(item.title)
            self.discovery_status.setText(f"Đã chọn từ khóa “{item.title}”. Đang tìm video liên quan…")
            self.start_search_discovery()
            return
        if not item.url:
            QMessageBox.information(self, "Không có liên kết", "Kết quả này không có liên kết video công khai để tải.")
            return
        self.url_input.setText(item.url)
        self.discovery_status.setText("Đã chuyển video được chọn sang ô tải. Nhấn “Kiểm tra & tải video” để tiếp tục.")

    def _refresh_queue_table(self):
        if not hasattr(self, "queue_table"):
            return
        self.queue_table.setRowCount(len(self.project.queue_items))
        for row, item in enumerate(self.project.queue_items):
            title = item.title or item.url
            status = item.status
            if item.status == "running":
                status = f"Đang chạy · {item.progress}%"
            elif item.error:
                status = f"{item.status} · {item.error[:80]}"
            result = Path(item.output_path).name if item.output_path else ""
            for column, value in enumerate((title, item.platform.title(), status, result)):
                cell = QTableWidgetItem(value)
                cell.setToolTip(item.url if column == 0 else value)
                self.queue_table.setItem(row, column, cell)
        pending = sum(item.status in {"pending", "paused"} for item in self.project.queue_items)
        complete = sum(item.status == "completed" for item in self.project.queue_items)
        self.queue_status.setText(f"{pending} chờ · {complete} hoàn tất")

    def enqueue_source_url(self):
        url = self.url_input.text().strip()
        try:
            normalized = validate_source_url(url)
            platform = detect_source_platform(normalized)
        except DownloaderError as error:
            QMessageBox.warning(self, "Không thể thêm vào hàng đợi", str(error))
            return
        if any(item.url == normalized and item.status in {"pending", "running", "paused"} for item in self.project.queue_items):
            QMessageBox.information(self, "Đã có trong hàng đợi", "Liên kết này đang chờ hoặc đang tải.")
            return
        self.project.queue_items.append(QueueItem(url=normalized, platform=platform))
        self._refresh_queue_table()
        self.autosave()

    def remove_selected_queue_item(self):
        row = self.queue_table.currentRow()
        if row < 0 or row >= len(self.project.queue_items):
            QMessageBox.information(self, "Chưa chọn mục", "Hãy chọn một mục trong hàng đợi.")
            return
        item = self.project.queue_items[row]
        if item is self.queue_active_item:
            QMessageBox.information(self, "Đang tải", "Không thể bỏ mục đang hoạt động. Hãy hủy tác vụ trước.")
            return
        self.project.queue_items.pop(row)
        self._refresh_queue_table()
        self.autosave()

    def start_download_queue(self):
        if self.active_worker and self.active_worker.isRunning():
            QMessageBox.information(self, "Đang có tác vụ", "Hãy chờ hoặc hủy tác vụ hiện tại trước.")
            return
        if not any(item.status in {"pending", "paused"} for item in self.project.queue_items):
            QMessageBox.information(self, "Hàng đợi trống", "Thêm ít nhất một URL trước khi chạy.")
            return
        self.queue_running = True
        self._start_next_queue_item()

    def _start_next_queue_item(self):
        if not self.queue_running or (self.active_worker and self.active_worker.isRunning()):
            return
        item = next((entry for entry in self.project.queue_items if entry.status in {"pending", "paused"}), None)
        if item is None:
            self.queue_running = False
            self.queue_active_item = None
            self.queue_phase = ""
            self._refresh_queue_table()
            self.statusBar().showMessage("Hàng đợi tải nguồn đã hoàn tất", 7000)
            return
        cookie_file = self.cookie_files.get(item.platform)
        if item.platform == "douyin" and not cookie_file:
            item.status = "paused"
            item.error = "Cần cookies.txt Douyin trước khi tải"
            self.queue_running = False
            self._refresh_queue_table()
            QMessageBox.information(self, "Hàng đợi tạm dừng", "Một mục Douyin cần cookies.txt. Hãy cung cấp cookie rồi chạy lại hàng đợi.")
            return
        self.queue_active_item = item
        self.queue_inspected_info = None
        self.queue_phase = "inspect"
        item.status, item.progress, item.error = "running", 0, ""
        job = JobRecord(kind="queue_download", label="Hàng đợi: kiểm tra nguồn", status="running")
        self.project.jobs.append(job)
        self.active_job = job
        worker = DownloadWorker("inspect", item.url, cookie_file=cookie_file)
        self.active_worker = worker
        worker.inspected.connect(self._queue_inspected)
        worker.stage.connect(self._job_stage_changed)
        worker.failed.connect(self._queue_failed)
        worker.finished.connect(self._queue_worker_finished)
        self._refresh_queue_table()
        self._begin_job_display("Hàng đợi tải nguồn", f"Đang kiểm tra {item.platform.title()}", determinate=False)
        self.cancel_job_button.setEnabled(True)
        self.cancel_job_button.show()
        worker.start()

    def _queue_inspected(self, info: SourceInfo):
        self.queue_inspected_info = info
        if self.queue_active_item:
            self.queue_active_item.title = info.title
            self._refresh_queue_table()
        self._job_stage_changed("Metadata hợp lệ · chuẩn bị tải video")

    def _queue_start_download(self):
        item, info = self.queue_active_item, self.queue_inspected_info
        if not item or not info:
            self._queue_failed("Không nhận được metadata nguồn")
            self._start_next_queue_item()
            return
        self.queue_phase = "download"
        destination = self._artifact_directory() / "queue" / item.id
        worker = DownloadWorker(
            "download", info.url, destination, cookie_file=self.cookie_files.get(item.platform),
            max_height=int(self.source_quality.currentData() or 1080),
        )
        self.active_worker = worker
        worker.progress.connect(self._queue_progress)
        worker.stage.connect(self._job_stage_changed)
        worker.completed.connect(self._queue_download_completed)
        worker.failed.connect(self._queue_failed)
        worker.finished.connect(self._queue_worker_finished)
        self._begin_job_display("Hàng đợi tải nguồn", f"Đang tải: {info.title}", determinate=True)
        worker.start()

    def _queue_progress(self, value: int):
        self._job_progress_changed(value)
        if self.queue_active_item:
            self.queue_active_item.progress = value
            self._refresh_queue_table()

    def _queue_download_completed(self, output_path: str):
        item, info = self.queue_active_item, self.queue_inspected_info
        if not item or not info:
            return
        try:
            probe_media(Path(output_path))
        except MediaEngineError as error:
            self._queue_failed(str(error))
            return
        item.status, item.progress, item.output_path = "completed", 100, output_path
        if self.active_job:
            self.active_job.status, self.active_job.progress, self.active_job.output_path = "completed", 100, output_path
        try:
            append_download_manifest(self._artifact_directory(), url=info.url, title=info.title, uploader=info.uploader, media_path=Path(output_path))
        except OSError:
            pass
        self._end_job_display("success", f"Đã tải: {Path(output_path).name}")
        self.cancel_job_button.hide()
        self._refresh_queue_table()
        self.autosave()

    def _queue_failed(self, error: str):
        item = self.queue_active_item
        if item:
            item.status = "cancelled" if "hủy" in error.lower() else "failed"
            item.error = error
        if self.active_job:
            self.active_job.status = "cancelled" if "hủy" in error.lower() else "failed"
            self.active_job.error = error
        if "hủy" in error.lower():
            self.queue_running = False
        self._end_job_display("cancelled" if "hủy" in error.lower() else "failed", error)
        self.cancel_job_button.hide()
        self._refresh_queue_table()
        self.autosave()

    def _queue_worker_finished(self):
        worker = self.sender()
        if worker is not self.active_worker:
            return
        phase = self.queue_phase
        self.active_worker = None
        if phase == "inspect" and self.queue_active_item and self.queue_active_item.status == "running" and self.queue_inspected_info:
            QTimer.singleShot(0, self._queue_start_download)
            return
        self.active_job = None
        self.queue_active_item = None
        self.queue_inspected_info = None
        self.queue_phase = ""
        self._refresh_queue_table()
        if self.queue_running:
            QTimer.singleShot(0, self._start_next_queue_item)

    def check_url(self):
        url = self.url_input.text().strip()
        if not url:
            QMessageBox.information(self, "Thiếu liên kết", "Hãy dán URL Douyin hoặc Bilibili.")
            return
        try:
            normalized_url = validate_source_url(url)
        except DownloaderError as error:
            QMessageBox.warning(self, "Nguồn chưa hỗ trợ", str(error))
            return
        platform = detect_source_platform(normalized_url)
        selected_platform = self.source_platform.currentData()
        if selected_platform and selected_platform != platform:
            QMessageBox.warning(
                self, "Sai nền tảng",
                f"Bạn đã chọn {selected_platform.title()} nhưng liên kết thuộc {platform.title()}. Hãy chọn Tự động hoặc đúng nền tảng.",
            )
            return
        self._set_cookie_platform(platform)
        if platform == "douyin" and not self.cookie_file_path and not self.cookie_browser.currentData():
            self.show_cookie_controls()
            QMessageBox.information(
                self, "Cần cookie Douyin", "Hãy chọn cookies.txt hoặc tạo cookie từ trình duyệt một lần."
            )
            return
        if self.active_worker and self.active_worker.isRunning():
            QMessageBox.information(self, "Đang có tác vụ", "Hãy chờ hoặc hủy tác vụ hiện tại trước.")
            return
        self.last_source_info = None
        cookie_mode = "cookies.txt" if self.cookie_file_path else ("browser" if self.cookie_browser.currentData() else "không dùng cookie")
        self._append_activity_log(f"URL: {normalized_url}", "SOURCE")
        self._append_activity_log(
            f"Nền tảng: {platform.title()} | tối đa {int(self.source_quality.currentData() or 1080)}p | xác thực: {cookie_mode}",
            "SOURCE",
        )
        self.source_info_card.hide()
        self.source_check_button.setText("Đang kiểm tra…")
        job = JobRecord(kind="source_inspect", label="Kiểm tra liên kết", status="running")
        self.project.jobs.append(job)
        self.active_job = job
        browser = self.cookie_browser.currentData()
        worker = DownloadWorker(
            "inspect", normalized_url, cookie_browser=browser, cookie_file=self.cookie_file_path
        )
        self.active_worker = worker
        worker.inspected.connect(self._source_inspected)
        worker.failed.connect(self._job_failed)
        worker.stage.connect(self._job_stage_changed)
        worker.finished.connect(self._worker_finished)
        self._begin_job_display("Kiểm tra và tải video", "Đang kiểm tra liên kết", determinate=False)
        self.cancel_job_button.hide()
        worker.start()

    def _source_inspected(self, info: SourceInfo):
        if self.active_job:
            self.active_job.status = "completed"
            self.active_job.progress = 100
        self.job_progress.setRange(0, 100)
        self.job_progress.setValue(100)
        self.job_progress.hide()
        self.job_stage_label.setText("Metadata hợp lệ · đang chuyển sang tải video")
        self.project.rights_confirmed = True
        self.project.name = info.title
        self.source_info_title.setText(info.title)
        duration = f"{info.duration_seconds // 60}:{info.duration_seconds % 60:02d}" if info.duration_seconds else "không rõ thời lượng"
        self.source_info_details.setText(
            f"{info.platform.title()} · {info.uploader} · {duration} · {info.extractor}"
        )
        self._append_activity_log(f"Metadata: {info.title}", "META")
        self._append_activity_log(
            f"Tác giả: {info.uploader} | thời lượng: {duration} | extractor: {info.extractor}", "META"
        )
        self.source_info_card.show()
        self.last_source_info = info
        self.last_source_cookie_browser = self.cookie_browser.currentData()
        self.last_source_cookie_file = self.cookie_file_path
        self.pending_download_info = info
        self.pending_cookie_browser = self.last_source_cookie_browser
        self.pending_cookie_file = self.last_source_cookie_file
        self.source_check_button.setText("Đang tải video…")
        self.source_check_button.setEnabled(False)
        self.source_download_button.setEnabled(False)
        # _worker_finished starts the download after the inspection thread releases.

    def confirm_source_download(self):
        info = self.last_source_info
        if info is None:
            QMessageBox.information(self, "Chưa có metadata", "Hãy kiểm tra liên kết trước.")
            return
        answer = QMessageBox.question(
            self,
            "Xác nhận quyền sử dụng",
            "Bạn xác nhận có quyền tải, chỉnh sửa và xuất bản nội dung này?",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.project.rights_confirmed = True
        self.project.name = info.title
        self.source_download_button.setEnabled(False)
        self._start_download_job(info, self.last_source_cookie_browser, self.last_source_cookie_file)

    def _start_download_job(self, info: SourceInfo, cookie_browser: str | None = None,
                            cookie_file: str | None = None):
        destination = self._artifact_directory() / "source"
        quality = int(self.source_quality.currentData() or 1080)
        self._append_activity_log(f"Chuẩn bị tải: {info.title}", "DOWNLOAD")
        self._append_activity_log(f"Định dạng MP4, giới hạn {quality}p | đích: {destination}", "DOWNLOAD")
        job = JobRecord(kind="download", label="Tải video nguồn", status="running")
        self.project.jobs.append(job)
        self.active_job = job
        worker = DownloadWorker(
            "download", info.url, destination, cookie_browser, cookie_file,
            max_height=quality,
        )
        self.active_worker = worker
        worker.progress.connect(self._job_progress_changed)
        worker.stage.connect(self._job_stage_changed)
        worker.completed.connect(lambda path: self._download_completed(path, info))
        worker.failed.connect(self._job_failed)
        worker.finished.connect(self._worker_finished)
        self._begin_job_display("Tải video nguồn", "Đang chuẩn bị downloader", determinate=True)
        self.cancel_job_button.setEnabled(True)
        self.cancel_job_button.show()
        worker.start()

    def _download_completed(self, output_path: str, info: SourceInfo):
        source = Path(output_path)
        try:
            media = probe_media(source)
        except MediaEngineError as error:
            self._job_failed(str(error))
            return
        if self.active_job:
            self.active_job.status = "completed"
            self.active_job.progress = 100
            self.active_job.output_path = output_path
        self.project.asset = MediaAsset(
            origin_type="url", path=str(source), source_url=info.url, managed_copy=True,
            size_bytes=source.stat().st_size, suffix=source.suffix.lower(), duration_ms=media.duration_ms,
            width=media.width, height=media.height, frame_rate=media.frame_rate,
            video_codec=media.video_codec, audio_codec=media.audio_codec,
            audio_channels=media.audio_channels, sample_rate=media.sample_rate,
            container_format=media.container_format,
        )
        self.project.completed_steps = ["Nguồn"]
        self.project.rights_confirmed = True
        try:
            append_download_manifest(
                self._artifact_directory(), url=info.url, title=info.title,
                uploader=info.uploader, media_path=source,
            )
        except OSError:
            # The downloaded media remains usable even if the optional history file cannot be updated.
            pass
        self.current_media_path = str(source)
        self._append_activity_log(
            f"Tệp đầu ra: {source.name} | {human_size(source.stat().st_size)} | {media.width}×{media.height} | {human_duration(media.duration_ms)}",
            "OUTPUT",
        )
        self.player.setSource(QUrl.fromLocalFile(str(source)))
        self.job_label.setText("✓ Tải và kiểm tra video hoàn tất")
        self._end_job_display("success", "Đã tải, ghép và probe media")
        self.job_progress.setValue(100)
        self.cancel_job_button.hide()
        self.source_download_button.setEnabled(True)
        self.source_check_button.setText("Kiểm tra & tải video")
        self.source_info_card.hide()
        self._sync_from_project()
        self.autosave()
        QTimer.singleShot(0, lambda: self.select_step(1))

    def _sync_from_project(self):
        full_name = self.project.name
        compact_name = full_name if len(full_name) <= 72 else full_name[:69] + "…"
        self.project_name_label.setText(compact_name)
        self.project_name_label.setToolTip(full_name)
        self.rights.setChecked(self.project.rights_confirmed)
        settings = self.project.settings
        self.source_language.setCurrentText(settings.source_language)
        self.target_language.setCurrentText(settings.target_language)
        self.processing_mode.setCurrentText(settings.processing_mode)
        style_index = self.tts_style.findData(settings.tts_style)
        if style_index >= 0:
            self.tts_style.setCurrentIndex(style_index)
        self.subtitles_enabled.setChecked(settings.subtitles_enabled)
        self.dubbing_enabled.setChecked(settings.dubbing_enabled)
        self.subtitle_position.setCurrentText(settings.subtitle_position)
        self.subtitle_style.setCurrentText(settings.subtitle_style)
        self.edit_controls["Tỷ lệ khung hình"].setCurrentText(settings.edit_aspect_ratio)
        self.edit_speed.setValue(settings.edit_speed)
        self.edit_controls["Khung / nền"].setCurrentText(settings.edit_frame)
        self.edit_controls["Màu sắc"].setCurrentText(settings.edit_color)
        self.subtitle_old_mode.setCurrentText(settings.old_subtitle_mode)
        self.edit_audio_mode.setCurrentText(settings.audio_mode)
        self.short_duration.setValue(settings.short_duration_seconds)
        self.short_ratio.setCurrentText(settings.short_aspect_ratio)
        self.replacement_audio_fit.setCurrentText(settings.replacement_audio_fit)
        self.replacement_audio_label.setText(
            Path(settings.replacement_audio_path).name if settings.replacement_audio_path else "Chưa chọn audio"
        )
        self.replacement_audio_label.setToolTip(settings.replacement_audio_path or "Chọn nhạc hoặc audio thay thế")
        self._sync_replacement_audio_controls(self.edit_audio_mode.currentText())
        profile_index = self.performance_profile.findData(settings.performance_profile)
        if profile_index >= 0:
            self.performance_profile.setCurrentIndex(profile_index)
        self.stt_segment_seconds = settings.stt_segment_seconds or getattr(self, "stt_segment_seconds", 600)
        preset_index = self.export_preset.findText(settings.export_preset)
        if preset_index >= 0:
            self.export_preset.setCurrentIndex(preset_index)
        self.rights_note.setText(settings.rights_note)
        if hasattr(self, "logo_overlay"):
            self.logo_overlay.set_asset(settings.logo_path)
            self.logo_overlay.move(settings.logo_x, settings.logo_y)
            self.logo_overlay.resize(settings.logo_width, settings.logo_height)
            self.logo_overlay.set_border_color(settings.logo_border_color)
            self.logo_overlay.setVisible(bool(settings.logo_path))
        asset = self.project.asset
        if asset.path:
            self.media_card.show()
            self.media_name.setText(asset.display_name)
            self.media_path.setText(asset.path)
            self._set_metadata([
                ("Nguồn", "Tệp trên máy · liên kết, không sao chép"),
                ("Container", asset.container_format or asset.suffix.lstrip(".").upper() or "Không rõ"),
                ("Dung lượng", human_size(asset.size_bytes)),
                ("Thời lượng", human_duration(asset.duration_ms) if asset.duration_ms else "Đang đọc…"),
                ("Hình ảnh", f"{asset.width}×{asset.height} · {asset.frame_rate:.3g} fps · {asset.video_codec or 'không có'}"),
                ("Âm thanh", f"{asset.audio_codec or 'không có'} · {asset.audio_channels or 0} kênh · {asset.sample_rate or 0} Hz"),
                ("Trạng thái", "Sẵn sàng xử lý"),
            ])
        else:
            self.media_card.hide()
        self._refresh_queue_table()
        self._refresh_subtitle_table()
        self._refresh_translation_table()

    def _set_metadata(self, rows):
        self.metadata.setRowCount(len(rows))
        for row, (key, value) in enumerate(rows):
            self.metadata.setItem(row, 0, QTableWidgetItem(key))
            self.metadata.setItem(row, 1, QTableWidgetItem(value))
        self.metadata.resizeColumnsToContents()

    def _duration_changed(self, duration):
        self.position_slider.setRange(0, duration)
        self.project.asset.duration_ms = duration
        if self.project.asset.path:
            self._sync_from_project()

    def _position_changed(self, position):
        self.position_slider.setValue(position)
        self.time_label.setText(f"{human_duration(position)} / {human_duration(self.player.duration())}")

    def _media_status_changed(self, status):
        if status == QMediaPlayer.MediaStatus.LoadingMedia:
            self.preview_status.setText("Đang nạp video xem trước…")
        elif status in {QMediaPlayer.MediaStatus.LoadedMedia, QMediaPlayer.MediaStatus.BufferedMedia}:
            name = Path(self.current_media_path).name if self.current_media_path else "video"
            self.preview_status.setText(f"Sẵn sàng · {name}")
            if not self.preview_priming and self.player.playbackState() != QMediaPlayer.PlaybackState.PlayingState:
                self.preview_priming = True
                self.preview_previous_volume = self.audio_output.volume()
                self.audio_output.setVolume(0.0)
                self.player.play()
                QTimer.singleShot(500, self._finish_preview_priming)
        if status == QMediaPlayer.MediaStatus.InvalidMedia:
            self.job_label.setText("! Qt Multimedia không thể phát tệp này\nPipeline FFmpeg có thể vẫn hỗ trợ sau khi cài engine")
            self.preview_status.setText("Không thể phát video gốc · hãy tạo proxy H.264/AAC")

    def _finish_preview_priming(self):
        if not self.preview_priming:
            return
        self.player.pause()
        if self.player.position() <= 0:
            self.player.setPosition(1)
        self.audio_output.setVolume(self.preview_previous_volume)
        self.preview_priming = False

    def _media_error(self, _error, message):
        detail = message or self.player.errorString() or "Codec hoặc container không được Qt Multimedia hỗ trợ"
        proxy = Path(self.project.asset.proxy_path) if self.project.asset.proxy_path else None
        if proxy and proxy.is_file() and str(proxy) != self.current_media_path:
            self.preview_status.setText("Video gốc không phát được · đang chuyển sang proxy…")
            self.current_media_path = str(proxy)
            self.player.setSource(QUrl.fromLocalFile(str(proxy)))
            return
        self.preview_status.setText(f"Lỗi preview: {detail} · tạo proxy để khắc phục")
        self.preview_status.setToolTip(detail)

    def _toggle_subtitle_overlay(self, position: str):
        if not hasattr(self, "subtitle_overlay"):
            return
        custom = position == "Tự chọn vị trí"
        self.subtitle_overlay.setVisible(custom)
        if custom and self.subtitle_overlay.parentWidget():
            self.subtitle_overlay.setText("PHỤ ĐỀ · KÉO ĐỂ ĐẶT VỊ TRÍ")
            self.subtitle_overlay.resize(200, 40)
            parent = self.subtitle_overlay.parentWidget()
            x = max(0, (parent.width() - self.subtitle_overlay.width()) // 2)
            y = max(0, parent.height() - self.subtitle_overlay.height() - 36)
            self.subtitle_overlay.move(x, y)
            self.subtitle_overlay.raise_()

    def open_logo_tool(self):
        """Reveal the direct-manipulation logo box; no configuration modal."""
        self._sync_logo_overlay()
        self.logo_overlay.setVisible(True)
        self.logo_overlay.raise_()

    def choose_logo_asset(self):
        selected, _ = QFileDialog.getOpenFileName(
            self, "Chọn ảnh hoặc icon che logo", "",
            "Hình ảnh (*.png *.jpg *.jpeg *.webp *.bmp);;Tất cả tệp (*)",
        )
        if not selected:
            return
        self.project.settings.logo_path = selected
        self.logo_overlay.set_asset(selected)
        self.logo_overlay.setVisible(True)
        self.logo_overlay.raise_()
        self._sync_logo_overlay()
        self.autosave()

    def choose_replacement_audio(self):
        selected, _ = QFileDialog.getOpenFileName(
            self, "Chọn audio thay thế", "",
            "Audio (*.mp3 *.m4a *.aac *.wav *.flac *.ogg);;Tất cả tệp (*)",
        )
        if not selected:
            return
        self.project.settings.replacement_audio_path = selected
        self.replacement_audio_label.setText(Path(selected).name)
        self.replacement_audio_label.setToolTip(selected)
        self.edit_audio_mode.setCurrentText("Thay bằng audio đã chọn")
        self.autosave()

    def _sync_replacement_audio_controls(self, mode: str):
        if not hasattr(self, "replacement_audio_options"):
            return
        self.replacement_audio_options.setVisible(mode == "Thay bằng audio đã chọn")

    def remove_logo_asset(self):
        self.project.settings.logo_path = ""
        self.logo_overlay.set_asset("")
        self.logo_overlay.setVisible(True)
        self.autosave()

    def _sync_logo_overlay(self):
        settings = self.project.settings
        path = settings.logo_path
        self.logo_overlay.set_asset(path)
        self.logo_overlay.move(settings.logo_x, settings.logo_y)
        self.logo_overlay.resize(settings.logo_width, settings.logo_height)
        self.logo_overlay.set_border_color(settings.logo_border_color)

    def _logo_overlay_changed(self, x: int, y: int, width: int, height: int):
        settings = self.project.settings
        settings.logo_x, settings.logo_y = x, y
        settings.logo_width, settings.logo_height = width, height

    def _check_media_engine(self):
        try:
            capabilities = inspect_capabilities()
        except MediaEngineError as error:
            self.statusBar().showMessage(f"FFmpeg chưa sẵn sàng: {error}")
            return
        version = capabilities.version.replace("ffmpeg version ", "FFmpeg ").split(" Copyright")[0]
        codec = "H.264 sẵn sàng" if capabilities.has_h264 else "thiếu H.264 encoder"
        self.statusBar().showMessage(f"Offline · {version} · {codec} · Không phát sinh quota")

    def _artifact_directory(self) -> Path:
        root = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.CacheLocation))
        path = root / "projects" / self.project.id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _performance_profile_changed(self, _index: int):
        """Keep the default local transcription settings safe for modest hardware."""
        profile = self.performance_profile.currentData() if hasattr(self, "performance_profile") else "weak"
        profiles = {
            "weak": (600, "STT: faster-whisper small · CPU int8 · chia tối đa 10 phút"),
            "balanced": (900, "STT: faster-whisper small · CPU int8 · chia tối đa 15 phút"),
            "quality": (900, "STT: faster-whisper small · CPU int8 · ưu tiên chất lượng"),
        }
        seconds, status = profiles.get(profile, profiles["weak"])
        self.stt_segment_seconds = seconds
        if hasattr(self, "model_status"):
            self.model_status.setText(status)
        if profile == "weak" and hasattr(self, "processing_mode"):
            self.processing_mode.setCurrentText("Offline")

    def _apply_export_preset(self, _index: int):
        if not hasattr(self, "export_preset"):
            return
        presets = {
            "reels": ("9:16", 90),
            "youtube": ("16:9", 180),
            "facebook": ("1:1", 90),
        }
        ratio, duration = presets.get(self.export_preset.currentData(), presets["reels"])
        self.short_ratio.setCurrentText(ratio)
        self.short_duration.setValue(duration)
        self.statusBar().showMessage(f"Đã áp dụng preset xuất {self.export_preset.currentText()}", 3000)

    def show_model_status(self):
        """A local-only model overview; no model is downloaded without user action."""
        piper_state = "sẵn sàng" if vietnamese_piper_model() else "chưa thấy model Piper tiếng Việt"
        try:
            sapi_count = len(list_sapi_voices())
        except TtsError:
            sapi_count = 0
        dialog = QDialog(self)
        dialog.setWindowTitle("Trạng thái model local")
        dialog.setMinimumWidth(420)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("Phiên âm mặc định: faster-whisper Small · CPU int8 · Offline"))
        layout.addWidget(QLabel(f"Lồng tiếng: Piper tiếng Việt {piper_state}; Windows Speech: {sapi_count} giọng"))
        note = QLabel("Ứng dụng chỉ dùng engine local đã chọn. Model không được tự tải và không dùng quota AI.")
        note.setWordWrap(True)
        layout.addWidget(note)
        close_button = QPushButton("Đóng")
        close_button.clicked.connect(dialog.accept)
        layout.addWidget(close_button)
        dialog.exec()

    def start_subtitle_pipeline(self):
        if not self.project.asset.path:
            QMessageBox.information(self, "Chưa có video", "Hãy import hoặc tải video trước khi tạo phụ đề.")
            return
        if self.active_worker and self.active_worker.isRunning():
            QMessageBox.information(self, "Đang có tác vụ", "Hãy chờ hoặc hủy tác vụ hiện tại trước.")
            return
        self.subtitle_pipeline_active = True
        self.subtitle_pipeline_next = None
        self.statusBar().showMessage("Sẽ tạo lời thoại, bản dịch, lồng tiếng và video có phụ đề theo thứ tự", 7000)
        if self.project.subtitle_cues:
            self.subtitle_pipeline_next = "translation"
            self._job_stage_changed("Đã có SRT/lời thoại · ưu tiên dịch trực tiếp, không chạy STT lại")
            QTimer.singleShot(0, self._run_next_subtitle_pipeline_step)
            return
        self.start_stt_job()

    def _run_next_subtitle_pipeline_step(self):
        next_step = self.subtitle_pipeline_next
        self.subtitle_pipeline_next = None
        if not self.subtitle_pipeline_active:
            return
        if next_step == "translation":
            self.start_translation_job()
        elif next_step == "tts":
            self.start_tts_job()
        elif next_step == "subtitle":
            self.start_subtitle_preview_job()

    def start_stt_job(self):
        if not self.project.asset.path:
            QMessageBox.information(self, "Chưa có video", "Hãy import hoặc tải video trước khi phiên âm.")
            return
        if self.active_worker and self.active_worker.isRunning():
            QMessageBox.information(self, "Đang có tác vụ", "Hãy chờ hoặc hủy tác vụ hiện tại trước.")
            return
        directory = self._artifact_directory()
        cache_path = directory / "stt" / "transcript-small.json"
        if cache_path.is_file():
            try:
                cues, language, probability = load_transcript_cache(cache_path)
            except (OSError, ValueError, TypeError):
                cache_path.unlink(missing_ok=True)
            else:
                self.project.subtitle_cues = cues
                self._refresh_subtitle_table()
                self.job_label.setText(f"✓ Đã nạp transcript cache · {len(cues)} cue")
                self.job_stage_label.setText(f"Ngôn ngữ: {language} · độ tin cậy {probability:.0%}")
                self.job_label.setStyleSheet("color: #66dda0; font-weight: 600;")
                self.statusBar().showMessage("Đã dùng transcript cache · không chạy lại STT", 7000)
                if self.subtitle_pipeline_active:
                    self.subtitle_pipeline_next = "translation"
                    QTimer.singleShot(0, self._run_next_subtitle_pipeline_step)
                return
        audio_path = directory / "speech-16khz.wav"
        model_name = self.stt_model.currentData() or "small"
        job = JobRecord(kind="stt", label=f"Phiên âm local · Whisper {model_name}", status="running")
        self.project.jobs.append(job)
        self.active_job = job
        worker = SttWorker(
            Path(self.project.asset.path), audio_path, cache_path,
            self.project.asset.duration_ms, model_name, self.source_language.currentText(),
            self.stt_segment_seconds,
        )
        self.active_worker = worker
        worker.progress.connect(self._job_progress_changed)
        worker.stage.connect(self._job_stage_changed)
        worker.completed.connect(self._stt_completed)
        worker.failed.connect(self._job_failed)
        worker.finished.connect(self._worker_finished)
        self._begin_job_display(job.label, "Đang chuẩn bị audio và model", determinate=True)
        self.cancel_job_button.setEnabled(True)
        self.cancel_job_button.show()
        worker.start()

    def _stt_completed(self, payload):
        cues, language, probability, audio_path = payload
        self.project.subtitle_cues = cues
        self.project.translation_cues = []
        self.project.translation_language = ""
        self.project.asset.extracted_audio_path = audio_path
        if "Lời thoại" not in self.project.completed_steps:
            self.project.completed_steps.append("Lời thoại")
        if self.active_job:
            self.active_job.status = "completed"
            self.active_job.progress = 100
        self._refresh_subtitle_table()
        self._refresh_translation_table()
        self.job_label.setText(f"✓ Phiên âm hoàn tất · {len(cues)} cue")
        if self.subtitle_pipeline_active:
            self.subtitle_pipeline_next = "translation"
            self._job_stage_changed("Đã có lời thoại · chuẩn bị dịch")
            self.autosave()
            return
        self._end_job_display(
            "success", f"Ngôn ngữ: {language} · độ tin cậy {probability:.0%} · đã lưu cache"
        )
        self.job_progress.setValue(100)
        self.cancel_job_button.hide()
        self.autosave()

    def start_translation_job(self):
        self._sync_cues_from_table()
        if not self.project.subtitle_cues:
            QMessageBox.information(self, "Chưa có lời thoại", "Hãy chạy STT hoặc import SRT trước khi dịch.")
            self.select_step(1)
            return
        if self.active_worker and self.active_worker.isRunning():
            QMessageBox.information(self, "Đang có tác vụ", "Hãy chờ hoặc hủy tác vụ hiện tại trước.")
            return
        target = self.target_language.currentText()
        memory_path = self._artifact_directory() / "translation" / "memory.json"
        job = JobRecord(kind="translation", label=f"Dịch sang {target}", status="running")
        self.project.jobs.append(job)
        self.active_job = job
        worker = TranslationWorker(
            self.project.subtitle_cues, target, memory_path, self.processing_mode.currentText(),
        )
        self.active_worker = worker
        worker.progress.connect(self._job_progress_changed)
        worker.stage.connect(self._job_stage_changed)
        worker.completed.connect(self._translation_completed)
        worker.failed.connect(self._job_failed)
        worker.finished.connect(self._worker_finished)
        self._begin_job_display(job.label, "Đang kiểm tra bộ nhớ dịch", determinate=True)
        self.cancel_job_button.setEnabled(True)
        self.cancel_job_button.show()
        worker.start()

    def _translation_completed(self, payload):
        cues, target, hits, translated = payload
        self.project.translation_cues = cues
        self.project.translation_language = target
        # Save a local review report alongside the auto-generated translated SRT.
        review_issues, review_path = self._review_translation(write_report=True)
        if "Dịch" not in self.project.completed_steps:
            self.project.completed_steps.append("Dịch")
        if self.active_job:
            self.active_job.status = "completed"
            self.active_job.progress = 100
        translated_srt = self._artifact_directory() / "translation" / (
            "subtitles-vi.srt" if target == "Tiếng Việt" else "subtitles-en.srt"
        )
        try:
            translated_srt.parent.mkdir(parents=True, exist_ok=True)
            translated_srt.write_text(
                serialize_srt([cue for cue in cues if cue.text.strip()]), encoding="utf-8-sig"
            )
        except OSError:
            translated_srt = None
        review_note = f"Translation review: {len(review_issues)} warning(s)"
        if review_path:
            review_note += f" · {review_path.name}"
        self._append_activity_log(review_note)
        self.statusBar().showMessage(f"SRT va bao cao kiem tra da san sang: {review_note}", 10000)
        self._refresh_translation_table()
        self.job_label.setText(f"✓ Dịch hoàn tất · {len(cues)} cue")
        if self.subtitle_pipeline_active:
            missing_translation = self._translation_missing_count()
            if missing_translation:
                self.subtitle_pipeline_active = False
                self.subtitle_pipeline_next = None
                self._end_job_display(
                    "failed", f"Dịch chưa đủ {missing_translation} cue · chưa tạo lồng tiếng để tránh mất nội dung"
                )
                QMessageBox.warning(
                    self, "Dịch chưa hoàn chỉnh",
                    f"Còn {missing_translation} cue trống. App đã dừng trước bước lồng tiếng để không bỏ sót nội dung.",
                )
                return
            self.subtitle_pipeline_next = "tts"
            self._job_stage_changed("Đã dịch xong · chuẩn bị tạo lồng tiếng")
            self.autosave()
            return
        detail = f"Bộ nhớ dịch: {hits} hit · dịch mới: {translated} cue"
        if translated_srt:
            detail += f" · SRT: {translated_srt.name}"
        self._end_job_display("success", detail)
        self.job_progress.setValue(100)
        self.cancel_job_button.hide()
        self.autosave()

    def _refresh_translation_table(self):
        self._refresh_subtitle_table()

    def _review_translation(self, write_report: bool = False) -> tuple[list[str], Path | None]:
        """Flag suspicious translated cues locally without altering the user's text."""
        source_cues = self.project.subtitle_cues
        translated_cues = self.project.translation_cues
        issues: list[str] = []
        target = self.project.translation_language or self.target_language.currentText()
        cjk = re.compile(r"[\u3400-\u9fff]")
        for index, source in enumerate(source_cues):
            original = source.text.strip()
            translated = translated_cues[index].text.strip() if index < len(translated_cues) else ""
            if original and not translated:
                issues.append(f"Cue {index + 1}: chua co ban dich.")
                continue
            if not translated:
                continue
            if target == "Tiếng Việt" and cjk.search(translated):
                issues.append(f"Cue {index + 1}: con ky tu Trung trong ban dich.")
            normalized_source = re.sub(r"\s+", " ", original).casefold()
            normalized_translation = re.sub(r"\s+", " ", translated).casefold()
            if normalized_source and normalized_source == normalized_translation:
                issues.append(f"Cue {index + 1}: ban dich trung nguyen van.")
            duration_seconds = max(0.1, (source.end_ms - source.start_ms) / 1000)
            if len(translated.replace(" ", "")) / duration_seconds > 24:
                issues.append(f"Cue {index + 1}: qua dai so voi thoi gian hien thi.")
        report_path: Path | None = None
        if write_report:
            report_path = self._artifact_directory() / "translation" / "translation-review.txt"
            try:
                report_path.parent.mkdir(parents=True, exist_ok=True)
                lines = [
                    f"Translation review: {target}",
                    f"Source cues: {len(source_cues)}",
                    f"Warnings: {len(issues)}",
                    "",
                    *(issues or ["No automatic structural warnings found."]),
                ]
                report_path.write_text("\n".join(lines), encoding="utf-8")
            except OSError:
                report_path = None
        return issues, report_path

    def _translation_missing_count(self) -> int:
        """Detect old grouped translations and incomplete local model results."""
        if not self.project.translation_cues:
            return 0
        missing = 0
        for index, source in enumerate(self.project.subtitle_cues):
            translated = self.project.translation_cues[index] if index < len(self.project.translation_cues) else None
            if source.text.strip() and (
                translated is None
                or not translated.text.strip()
                or translated.start_ms != source.start_ms
                or translated.end_ms != source.end_ms
            ):
                missing += 1
        return missing

    def check_translation(self):
        self._sync_cues_from_table()
        if not self.project.translation_cues:
            QMessageBox.information(self, "Chưa có bản dịch", "Hãy tạo bản dịch trước khi kiểm tra.")
            return
        issues, report_path = self._review_translation(write_report=True)
        if issues:
            preview = "\n".join(f"• {item}" for item in issues[:12])
            extra = f"\n… và {len(issues) - 12} cảnh báo khác." if len(issues) > 12 else ""
            QMessageBox.warning(self, "Cần kiểm tra bản dịch", f"Phát hiện {len(issues)} cảnh báo:\n\n{preview}{extra}")
        else:
            QMessageBox.information(self, "Kiểm tra bản dịch", "Không phát hiện lỗi hình thức. Hãy vẫn đọc lại nội dung trước khi xuất.")
        if report_path:
            self.statusBar().showMessage(f"Báo cáo kiểm tra đã lưu: {report_path}", 10000)

    def _translation_table_changed(self, item):
        if item.column() not in {4, 5}:
            return
        row = item.row()
        if row >= len(self.project.subtitle_cues):
            return
        source = self.project.subtitle_cues[row]
        while len(self.project.translation_cues) <= row:
            cue = self.project.subtitle_cues[len(self.project.translation_cues)]
            self.project.translation_cues.append(
                type(cue)(cue.start_ms, cue.end_ms, "", "translation")
            )
        target = self.project.translation_cues[row]
        target.start_ms = source.start_ms
        target.end_ms = source.end_ms
        target.text = item.text().replace(" ⏎ ", "\n")

    def start_subtitle_preview_job(self):
        if not self.project.asset.path:
            QMessageBox.information(self, "Chưa có video", "Hãy import hoặc tải video trước.")
            return
        if self.active_worker and self.active_worker.isRunning():
            QMessageBox.information(self, "Đang có tác vụ", "Hãy chờ hoặc hủy tác vụ hiện tại trước.")
            return
        cues = self._subtitle_cues_for_render()
        if not cues:
            QMessageBox.information(self, "Chưa có phụ đề", "Hãy chạy STT, import SRT hoặc tạo bản dịch trước.")
            return
        directory = self._artifact_directory() / "subtitle-preview"
        ass_path = directory / "subtitles.ass"
        output_path = directory / "preview-subtitled.mp4"
        try:
            write_ass(
                ass_path, cues, self.project.asset.width, self.project.asset.height,
                self.subtitle_style.currentText(), self.subtitle_position.currentText(),
            )
        except OSError as error:
            QMessageBox.critical(self, "Không thể tạo ASS", str(error))
            return
        output_path.unlink(missing_ok=True)
        job = JobRecord(kind="subtitle_preview", label="Render preview phụ đề", status="running")
        self.project.jobs.append(job)
        self.active_job = job
        subtitle_source = Path(self.project.asset.dubbed_video_path) if (
            self.subtitle_pipeline_active and self.project.asset.dubbed_video_path
            and Path(self.project.asset.dubbed_video_path).is_file()
        ) else Path(self.project.asset.path)
        worker = SubtitleRenderWorker(subtitle_source, ass_path, output_path, self.project.asset.duration_ms)
        self.active_worker = worker
        worker.progress.connect(self._job_progress_changed)
        worker.stage.connect(self._job_stage_changed)
        worker.completed.connect(self._subtitle_preview_completed)
        worker.failed.connect(self._job_failed)
        worker.finished.connect(self._worker_finished)
        self._begin_job_display(job.label, "Đang tạo ASS theo style đã chọn", determinate=True)
        self.cancel_job_button.setEnabled(True)
        self.cancel_job_button.show()
        worker.start()

    def _subtitle_preview_completed(self, output_path: str):
        if self.active_job:
            self.active_job.status = "completed"
            self.active_job.progress = 100
            self.active_job.output_path = output_path
        self.project.asset.proxy_path = output_path
        self.current_media_path = output_path
        self.player.setSource(QUrl.fromLocalFile(output_path))
        self.job_label.setText("✓ Video đã có phụ đề và lồng tiếng")
        self._end_job_display("success", "Đã nạp video có phụ đề/lồng tiếng vào preview · dùng Xuất gói video để tạo file cuối")
        self.job_progress.setValue(100)
        self.cancel_job_button.hide()
        self.subtitle_pipeline_active = False
        self.subtitle_pipeline_next = None
        self.autosave()
        QTimer.singleShot(0, lambda: self.select_step(1))

    def start_tts_job(self):
        if not self.project.asset.path:
            QMessageBox.information(self, "Chưa có video", "Hãy import hoặc tải video trước.")
            return
        if self.active_worker and self.active_worker.isRunning():
            QMessageBox.information(self, "Đang có tác vụ", "Hãy chờ hoặc hủy tác vụ hiện tại trước.")
            return
        missing_translation = self._translation_missing_count()
        if self.project.translation_cues and missing_translation:
            QMessageBox.warning(
                self, "Bản dịch chưa đầy đủ",
                f"Còn {missing_translation} cue thiếu hoặc lệch timestamp. Hãy chạy lại tạo phụ đề để dịch đủ trước khi lồng tiếng.",
            )
            return
        cues = self.project.translation_cues or self.project.subtitle_cues
        cues = [cue for cue in cues if cue.text.strip()]
        if not cues:
            QMessageBox.information(self, "Chưa có lời thoại", "Hãy chạy STT hoặc import SRT trước khi tạo lồng tiếng.")
            return
        voice = self.tts_voice.currentData()
        if self.project.translation_language == "Tiếng Việt" and not piper_model_for_voice(voice or PIPER_VI_ID):
            QMessageBox.warning(
                self, "Thiếu giọng tiếng Việt",
                "Bản dịch tiếng Việt đã có, nhưng chưa thấy model Piper tiếng Việt đã chọn. Hãy đặt cặp .onnx và .onnx.json vào thư mục .models rồi mở lại app.",
            )
            return
        if not voice:
            QMessageBox.warning(self, "Thiếu giọng đọc", "Không có Windows Speech voice khả dụng.")
            return
        if self.project.translation_language == "Tiếng Việt" and not is_piper_voice(voice):
            QMessageBox.warning(
                self, "Chọn giọng Việt",
                "Vui lòng chọn một giọng Piper tiếng Việt đã cài để lồng tiếng Việt.",
            )
            return
        directory = self._artifact_directory() / "tts-preview"
        job = JobRecord(kind="tts_preview", label="Tạo preview lồng tiếng", status="running")
        self.project.jobs.append(job)
        self.active_job = job
        worker = TtsWorker(
            Path(self.project.asset.path), cues, voice, directory, self.project.asset.duration_ms,
            self.tts_style.currentData() or "natural",
        )
        self.active_worker = worker
        worker.progress.connect(self._job_progress_changed)
        worker.stage.connect(self._job_stage_changed)
        worker.completed.connect(self._tts_completed)
        worker.failed.connect(self._job_failed)
        worker.finished.connect(self._worker_finished)
        self._begin_job_display(job.label, "Đang chuẩn bị giọng đọc local", determinate=True)
        self.cancel_job_button.setEnabled(True)
        self.cancel_job_button.show()
        worker.start()

    def _tts_completed(self, output_path: str):
        if self.active_job:
            self.active_job.status = "completed"
            self.active_job.progress = 100
            self.active_job.output_path = output_path
        self.project.asset.proxy_path = output_path
        self.project.asset.dubbed_video_path = output_path
        self.dubbing_enabled.setChecked(True)
        self.current_media_path = output_path
        self.player.setSource(QUrl.fromLocalFile(output_path))
        self.job_label.setText("✓ Preview lồng tiếng hoàn tất")
        if self.subtitle_pipeline_active:
            self.subtitle_pipeline_next = "subtitle"
            self._job_stage_changed("Đã tạo lồng tiếng · chuẩn bị render phụ đề")
            self.autosave()
            return
        self._end_job_display("success", "Đã thay audio gốc bằng track lồng tiếng")
        self.job_progress.setValue(100)
        self.cancel_job_button.hide()
        self.autosave()
        QTimer.singleShot(0, lambda: self.select_step(1))

    def _export_render_settings(self) -> dict:
        return {
            "aspect_ratio": self.edit_controls["Tỷ lệ khung hình"].currentText(),
            "speed": self.edit_speed.value(),
            "frame": self.edit_controls["Khung / nền"].currentText(),
            "color": self.edit_controls["Màu sắc"].currentText(),
            "subtitle_style": self.subtitle_style.currentText(),
            "subtitle_position": self.subtitle_position.currentText(),
            "old_subtitle_mode": self.subtitle_old_mode.currentText(),
            "audio_mode": self.edit_audio_mode.currentText(),
            "replacement_audio_path": self.project.settings.replacement_audio_path,
            "replacement_audio_fit": self.replacement_audio_fit.currentText(),
            "short_aspect_ratio": self.short_ratio.currentText(),
            "short_duration_seconds": self.short_duration.value(),
            "export_preset": self.export_preset.currentText(),
            "logo_path": self.project.settings.logo_path,
            "logo_x": self.project.settings.logo_x,
            "logo_y": self.project.settings.logo_y,
            "logo_width": self.project.settings.logo_width,
            "logo_height": self.project.settings.logo_height,
        }

    def _subtitle_cues_for_render(self):
        """Use the same subtitle content decision for preview, full, and short exports."""
        self._sync_cues_from_table()
        if self.subtitle_style.currentText() == "Song ngữ" and self.project.translation_cues:
            return [
                type(source)(source.start_ms, source.end_ms, f"{source.text}\n{translated.text}", "bilingual")
                for source, translated in zip(self.project.subtitle_cues, self.project.translation_cues)
                if source.text.strip() or translated.text.strip()
            ]
        return [cue for cue in (self.project.translation_cues or self.project.subtitle_cues) if cue.text.strip()]

    def start_export_job(self):
        if not self.project.asset.path:
            QMessageBox.information(self, "Chưa có video", "Hãy import hoặc tải video trước khi xuất.")
            return
        if self.active_worker and self.active_worker.isRunning():
            QMessageBox.information(self, "Đang có tác vụ", "Hãy chờ hoặc hủy tác vụ hiện tại trước khi xuất.")
            return
        if self.edit_audio_mode.currentText() == "Thay bằng audio đã chọn":
            audio_path = Path(self.project.settings.replacement_audio_path)
            if not audio_path.is_file():
                QMessageBox.warning(self, "Chưa có audio", "Hãy chọn một tệp audio trước khi xuất video.")
                return
        if not self.run_quality_gate():
            QMessageBox.warning(self, "Quality Gate", "Không thể đọc video nguồn. Hãy kiểm tra lại video trước khi xuất.")
            return
        enabled = {key: check.isChecked() for key, check in self.export_output_checks.items()}
        if not any(enabled.values()):
            QMessageBox.information(self, "Chưa chọn đầu ra", "Hãy chọn ít nhất một tệp để xuất.")
            return
        if not self.project.rights_confirmed:
            answer = QMessageBox.question(
                self, "Xác nhận quyền sử dụng",
                "Bạn chưa xác nhận quyền sử dụng nội dung. Chỉ tiếp tục nếu bạn có quyền hoặc được phép biên tập/xuất bản.",
                QMessageBox.StandardButton.Cancel | QMessageBox.StandardButton.Yes,
                QMessageBox.StandardButton.Cancel,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        output_directory = self._artifact_directory() / "exports"
        cues = self._subtitle_cues_for_render()
        settings = self._export_render_settings()
        job = JobRecord(kind="export", label="Xuất gói video", status="running")
        self.project.jobs.append(job)
        self.active_job = job
        dubbed = Path(self.project.asset.dubbed_video_path) if self.dubbing_enabled.isChecked() else None
        render_source = dubbed if dubbed and dubbed.is_file() else Path(self.project.asset.path)
        self.active_worker = ExportWorker(
            render_source, output_directory, cues,
            (self.project.asset.width, self.project.asset.height), self.project.name,
            settings, enabled, self.project.asset.duration_ms, self.rights_note.text(),
        )
        self.active_worker.progress.connect(self._job_progress_changed)
        self.active_worker.stage.connect(self._job_stage_changed)
        self.active_worker.completed.connect(self._export_completed)
        self.active_worker.failed.connect(self._job_failed)
        self.active_worker.finished.connect(self._worker_finished)
        self._begin_job_display(job.label, "Đang chuẩn bị gói đầu ra", determinate=True)
        self.cancel_job_button.setEnabled(True)
        self.cancel_job_button.show()
        self.active_worker.start()

    def _export_completed(self, outputs: dict):
        if self.active_job:
            self.active_job.status = "completed"
            self.active_job.progress = 100
            self.active_job.output_path = str(self._artifact_directory() / "exports")
        names = ", ".join(Path(path).name for path in outputs.values())
        self.job_label.setText("✓ Xuất gói video hoàn tất")
        self._end_job_display("success", f"Đã tạo: {names}")
        self.job_progress.setValue(100)
        self.cancel_job_button.hide()
        self.statusBar().showMessage(f"Đã xuất {len(outputs)} tệp vào {self._artifact_directory() / 'exports'}", 10000)
        self.autosave()

    def start_proxy_job(self):
        if not self.project.asset.path:
            return
        destination = self._artifact_directory() / "preview-proxy.mp4"
        if destination.is_file():
            self.project.asset.proxy_path = str(destination)
            self.current_media_path = str(destination)
            self.player.setSource(QUrl.fromLocalFile(str(destination)))
            self.statusBar().showMessage("Đang dùng proxy đã cache", 5000)
            return
        self._start_media_job("proxy", "Tạo proxy H.264/AAC", destination)

    def start_audio_job(self):
        if not self.project.asset.path:
            return
        destination = self._artifact_directory() / "speech-16khz.wav"
        if destination.is_file():
            self.project.asset.extracted_audio_path = str(destination)
            self.statusBar().showMessage("Audio 16 kHz đã có trong cache", 5000)
            return
        self._start_media_job("audio", "Tách audio WAV 16 kHz", destination)

    def _start_media_job(self, kind: str, label: str, destination: Path):
        if self.active_worker and self.active_worker.isRunning():
            QMessageBox.information(self, "Đang có tác vụ", "Hãy chờ hoặc hủy tác vụ hiện tại trước.")
            return
        job = JobRecord(kind=kind, label=label, status="running")
        self.project.jobs.append(job)
        self.active_job = job
        self.active_worker = MediaWorker(
            kind, Path(self.project.asset.path), destination, self.project.asset.duration_ms
        )
        self.active_worker.progress.connect(self._job_progress_changed)
        self.active_worker.stage.connect(self._job_stage_changed)
        self.active_worker.completed.connect(self._job_completed)
        self.active_worker.failed.connect(self._job_failed)
        self.active_worker.finished.connect(self._worker_finished)
        self._begin_job_display(label, "Đang chuẩn bị tác vụ", determinate=True)
        self.cancel_job_button.setEnabled(True)
        self.cancel_job_button.show()
        self.active_worker.start()

    def _job_progress_changed(self, value: int):
        self.job_progress.setValue(value)
        if self.job_dialog_progress:
            self.job_dialog_progress.setValue(value)
        if self.active_job:
            self.active_job.progress = value
        # Progress updates can arrive dozens of times per second. Keep only
        # meaningful milestones in the readable activity log.
        if value >= 100 or value - self._last_logged_progress >= 10:
            self._last_logged_progress = value
            self._append_activity_log(f"Tiến độ {value}%", "PROGRESS")

    def _ensure_job_dialog(self):
        if self.job_dialog:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Đang xử lý video")
        # Window-modal keeps the editor locked but leaves the dialog itself
        # fully interactive on Windows (close and cancel always receive clicks).
        dialog.setModal(False)
        dialog.setWindowModality(Qt.WindowModality.WindowModal)
        dialog.setMinimumWidth(440)
        dialog.setObjectName("JobDialog")
        dialog.setWindowFlags(
            Qt.WindowType.Dialog | Qt.WindowType.WindowTitleHint | Qt.WindowType.WindowSystemMenuHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        dialog_layout = QVBoxLayout(dialog)
        dialog_layout.setContentsMargins(22, 20, 22, 18)
        dialog_layout.setSpacing(10)
        self.job_dialog_title = self._label("Đang chuẩn bị", "SectionTitle")
        self.job_dialog_stage = self._label("", "Muted")
        self.job_dialog_stage.hide()
        self.job_dialog_elapsed = self._label("Đã chạy: 00:00", "Muted")
        self.job_dialog_progress = QProgressBar()
        self.job_dialog_progress.setRange(0, 100)
        self.job_dialog_log = QPlainTextEdit()
        self.job_dialog_log.setObjectName("ActivityLog")
        self.job_dialog_log.setReadOnly(True)
        self.job_dialog_log.setStyleSheet(
            "QPlainTextEdit { background: #090f1c; color: #e4efff; border: 1px solid #3d8cff; "
            "border-radius: 6px; padding: 8px; font-family: Cascadia Mono, Consolas, monospace; font-size: 11px; }"
        )
        self.job_dialog_log.setMaximumBlockCount(200)
        self.job_dialog_log.setMinimumHeight(190)
        self.job_dialog_log.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.job_dialog_log.setPlaceholderText("Nhật ký tác vụ sẽ hiển thị tại đây…")
        self.job_dialog_cancel = QPushButton("Hủy tác vụ")
        self.job_dialog_cancel.setObjectName("Danger")
        self.job_dialog_cancel.clicked.connect(self.cancel_active_job)
        title_row = QHBoxLayout()
        title_row.addWidget(self.job_dialog_title)
        title_row.addStretch()
        title_row.addWidget(self.job_dialog_elapsed)
        dialog_layout.addLayout(title_row)
        dialog_layout.addWidget(self.job_dialog_progress)
        dialog_layout.addWidget(self.job_dialog_log)
        dialog_layout.addSpacing(3)
        dialog_layout.addWidget(self.job_dialog_cancel)
        dialog.rejected.connect(self.cancel_active_job)
        self.job_dialog = dialog

    def _append_activity_log(self, message: str, level: str = "INFO"):
        """Record useful events while suppressing noisy repeated worker callbacks."""
        text = " ".join(str(message).split())
        now = time.monotonic()
        if text == self._last_log_message and now - self._last_log_at < 4:
            return
        self._last_log_message = text
        self._last_log_at = now
        entry = f"[{time.strftime('%H:%M:%S')}] {level:<8} {text}"
        self.activity_log.append(entry)
        if len(self.activity_log) > 500:
            self.activity_log = self.activity_log[-500:]
        self._refresh_activity_log_views()

    def _refresh_activity_log_views(self):
        """Replace the document atomically; reliable for live QThread signals on Windows."""
        text = "\n".join(self.activity_log)
        for view in (self.job_dialog_log, self.log_view):
            if view is not None:
                view.setPlainText(text)
                view.verticalScrollBar().setValue(view.verticalScrollBar().maximum())

    def show_activity_log(self):
        if self.log_dialog is None:
            dialog = QDialog(self)
            dialog.setWindowTitle("Nhật ký hoạt động")
            dialog.setObjectName("LogDialog")
            dialog.resize(760, 460)
            layout = QVBoxLayout(dialog)
            layout.setContentsMargins(16, 14, 16, 14)
            layout.setSpacing(8)
            header = QHBoxLayout()
            header.addWidget(self._label("Nhật ký hoạt động", "SectionTitle"))
            header.addStretch()
            live = self._label("● LIVE", "Badge")
            header.addWidget(live)
            view = QPlainTextEdit()
            view.setObjectName("ActivityLog")
            view.setReadOnly(True)
            view.setStyleSheet(
                "QPlainTextEdit { background: #090f1c; color: #e4efff; border: 1px solid #3d8cff; "
                "border-radius: 6px; padding: 8px; font-family: Cascadia Mono, Consolas, monospace; font-size: 11px; }"
            )
            view.setMaximumBlockCount(500)
            view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
            view.setPlaceholderText("Chưa có hoạt động nào trong phiên này.")
            clear_button = QPushButton("Xóa nhật ký")
            clear_button.setObjectName("Secondary")
            clear_button.clicked.connect(self._clear_activity_log)
            copy_button = QPushButton("Sao chép")
            copy_button.setObjectName("Secondary")
            copy_button.clicked.connect(lambda: QApplication.clipboard().setText(view.toPlainText()))
            actions = QHBoxLayout()
            actions.addStretch()
            actions.addWidget(copy_button)
            actions.addWidget(clear_button)
            layout.addLayout(header)
            layout.addWidget(view, 1)
            layout.addLayout(actions)
            self.log_dialog = dialog
            self.log_view = view
        assert self.log_dialog is not None and self.log_view is not None
        self._refresh_activity_log_views()
        self.log_dialog.show()
        self.log_dialog.raise_()
        self.log_dialog.activateWindow()

    def _clear_activity_log(self):
        self.activity_log.clear()
        if self.log_view:
            self.log_view.clear()
        if self.job_dialog_log:
            self.job_dialog_log.clear()

    def _show_job_dialog(self, title: str, stage: str, determinate: bool):
        self._ensure_job_dialog()
        assert self.job_dialog and self.job_dialog_title and self.job_dialog_stage and self.job_dialog_progress and self.job_dialog_cancel
        self.job_dialog_title.setText(title)
        self.job_dialog_stage.setText(stage)
        self.job_dialog_progress.setRange(0, 100 if determinate else 0)
        if determinate:
            self.job_dialog_progress.setValue(0)
        if self.job_dialog_log:
            self._refresh_activity_log_views()
        self.job_dialog_cancel.setEnabled(True)
        self.job_dialog.show()
        self.job_dialog.raise_()
        self.job_dialog.activateWindow()

    def _hide_job_dialog(self):
        if self.job_dialog:
            self.job_dialog.hide()

    def _begin_job_display(self, title: str, stage: str, determinate: bool):
        self.job_label.setText(f"● {title}")
        self.job_label.setStyleSheet("color: #69adff; font-weight: 600;")
        self.job_stage_label.setText(stage)
        self.job_stage_label.setStyleSheet("color: #aebbd2;")
        self.job_progress.setRange(0, 100 if determinate else 0)
        if determinate:
            self.job_progress.setValue(0)
        self.job_progress.show()
        self.job_started_at = time.monotonic()
        self.job_elapsed_label.setText("Đã chạy: 00:00")
        self.job_clock.start()
        self._last_logged_progress = -10
        self._append_activity_log(f"Bắt đầu tác vụ: {title}", "START")
        self._append_activity_log(stage, "STEP")
        self._show_job_dialog(title, stage, determinate)

    def _job_stage_changed(self, stage: str):
        self.job_stage_label.setText(stage)
        if self.job_dialog_stage:
            self.job_dialog_stage.setText(stage)
        if self.active_job:
            self.active_job.stage = stage
        self._append_activity_log(stage, "STEP")

    def _update_job_elapsed(self):
        if not self.job_started_at:
            return
        elapsed = int(time.monotonic() - self.job_started_at)
        minutes, seconds = divmod(elapsed, 60)
        hours, minutes = divmod(minutes, 60)
        value = f"{hours:02d}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes:02d}:{seconds:02d}"
        progress = self.job_progress.value() if self.job_progress.maximum() else 0
        suffix = f" · {progress}%" if self.job_progress.maximum() else ""
        self.job_elapsed_label.setText(f"Đã chạy: {value}{suffix}")
        if self.job_dialog_elapsed:
            self.job_dialog_elapsed.setText(f"Đã chạy: {value}{suffix}")

    def _end_job_display(self, status: str, stage: str):
        self.job_clock.stop()
        self.job_stage_label.setText(stage)
        if status == "success":
            self.job_label.setStyleSheet("color: #66dda0; font-weight: 600;")
        elif status == "cancelled":
            self.job_label.setStyleSheet("color: #e5b567; font-weight: 600;")
        else:
            self.job_label.setStyleSheet("color: #ff8196; font-weight: 600;")
        self._update_job_elapsed()
        outcome = {"success": "Hoàn tất", "cancelled": "Đã hủy"}.get(status, "Lỗi")
        self._append_activity_log(f"{outcome}: {stage}", "DONE" if status == "success" else "ERROR")
        self._hide_job_dialog()

    def _job_completed(self, output_path: str):
        if not self.active_job:
            return
        self.active_job.status = "completed"
        self.active_job.progress = 100
        self.active_job.output_path = output_path
        if self.active_job.kind == "proxy":
            self.project.asset.proxy_path = output_path
            self.current_media_path = output_path
            self.player.setSource(QUrl.fromLocalFile(output_path))
        else:
            self.project.asset.extracted_audio_path = output_path
        self.job_label.setText(f"✓ {self.active_job.label} hoàn tất")
        self._end_job_display("success", "Artifact đã được kiểm tra và lưu vào cache")
        self.job_progress.setValue(100)
        self.cancel_job_button.hide()
        self.statusBar().showMessage(f"Đã tạo artifact: {Path(output_path).name}", 7000)
        self.autosave()

    def _job_failed(self, error: str):
        self.subtitle_pipeline_active = False
        self.subtitle_pipeline_next = None
        self._append_activity_log(error, "ERROR")
        if self.active_job:
            self.active_job.status = "cancelled" if "hủy" in error.lower() else "failed"
            self.active_job.error = error
            self.job_label.setText(f"✕ {self.active_job.label}")
            self.job_label.setToolTip(error)
            if self.active_job.kind == "download":
                self.source_download_button.setEnabled(True)
                self.source_check_button.setEnabled(True)
                self.source_check_button.setText("Kiểm tra & tải video")
            if self.active_job.kind == "discovery":
                self.discovery_hot_button.setEnabled(True)
                self.discovery_search_button.setEnabled(True)
            if self.active_job.kind == "source_inspect":
                self.source_check_button.setText("Kiểm tra lại liên kết")
            if self.active_job.kind in {"source_inspect", "download"} and any(
                marker in error.lower() for marker in ("cookie", "dpapi", "đăng nhập")
            ):
                self.show_cookie_controls()
        status = "cancelled" if "hủy" in error.lower() else "failed"
        self._end_job_display(status, "Đã hủy theo yêu cầu" if status == "cancelled" else error)
        self.job_progress.hide()
        self.cancel_job_button.hide()
        self.pending_download_info = None
        self.pending_cookie_browser = None
        self.pending_cookie_file = None

    def _worker_finished(self):
        worker = self.sender()
        if worker is not self.active_worker:
            return
        self.active_worker = None
        self.active_job = None
        if self.subtitle_pipeline_active and self.subtitle_pipeline_next:
            QTimer.singleShot(0, self._run_next_subtitle_pipeline_step)
            return
        pending = self.pending_download_info
        pending_browser = self.pending_cookie_browser
        pending_cookie_file = self.pending_cookie_file
        self.pending_download_info = None
        self.pending_cookie_browser = None
        self.pending_cookie_file = None
        if pending is not None:
            QTimer.singleShot(
                0, lambda: self._start_download_job(pending, pending_browser, pending_cookie_file)
            )

    def _active_source_platform(self, url: str | None = None) -> str:
        selected = self.source_platform.currentData() if hasattr(self, "source_platform") else None
        if selected:
            return selected
        if url:
            try:
                return detect_source_platform(url)
            except DownloaderError:
                pass
        return "douyin"

    def _set_cookie_platform(self, platform: str):
        self.cookie_platform = platform
        self.cookie_file_path = self.cookie_files.get(platform)
        if hasattr(self, "cookie_ready_label"):
            self.cookie_ready_label.setText(f"✓ Cookie {platform.title()} đã sẵn sàng")
        if hasattr(self, "cookie_file_label"):
            name = Path(self.cookie_file_path).name if self.cookie_file_path else "Chưa chọn cookies.txt"
            self.cookie_file_label.setText(name)
        if hasattr(self, "cookie_controls"):
            self._sync_cookie_controls()

    def _source_platform_changed(self, _index: int):
        platform = self._active_source_platform(self.url_input.text() if hasattr(self, "url_input") else None)
        self._set_cookie_platform(platform)
        if hasattr(self, "discovery_card"):
            self.discovery_card.setVisible(True)
            if platform == "bilibili":
                self.discovery_title.setText("Khám phá Bilibili")
                self.discovery_hint.setText("Xem danh sách thịnh hành hoặc tìm video công khai Bilibili.")
                self.discovery_status.setText("Bilibili discovery là best-effort; một số khu vực có thể yêu cầu đăng nhập.")
            else:
                self.discovery_title.setText("Khám phá Douyin")
                self.discovery_hint.setText("Hot search là từ khóa thịnh hành; chọn từ khóa để tìm video.")
                self.discovery_status.setText("Douyin discovery cần cookies.txt đang còn hiệu lực.")

    def choose_cookie_file(self):
        selected, _ = QFileDialog.getOpenFileName(
            self, "Chọn cookies.txt", "", "Netscape cookies (*.txt);;Tất cả tệp (*)"
        )
        if not selected:
            return
        try:
            self._persist_cookie_file(Path(selected))
        except OSError as error:
            QMessageBox.critical(self, "Không thể lưu cookie", str(error))
            return
        self.cookie_file_label.setText(Path(self.cookie_file_path).name + " · đã lưu trong ứng dụng")
        self.cookie_browser.setCurrentIndex(0)
        self._sync_cookie_controls()

    def create_cookie_file_from_browser(self):
        browser = self.cookie_browser.currentData()
        if not browser:
            QMessageBox.information(self, "Chưa chọn trình duyệt", "Hãy chọn Edge, Chrome hoặc Firefox trước.")
            return
        if self._browser_is_running(browser):
            executable = {"chrome": "Chrome", "edge": "Microsoft Edge", "firefox": "Firefox"}.get(browser, browser)
            QMessageBox.warning(
                self,
                "Trình duyệt đang chạy",
                f"{executable} đang chạy và có thể khóa cookie database.\n\n"
                "Hãy đóng toàn bộ cửa sổ trình duyệt, chờ vài giây và kiểm tra Task Manager nếu trình duyệt vẫn chạy nền, sau đó nhấn lại “Tạo từ browser”.",
            )
            return
        if self.active_worker and self.active_worker.isRunning():
            QMessageBox.information(self, "Đang có tác vụ", "Hãy chờ tác vụ hiện tại hoàn tất.")
            return
        destination = self._artifact_directory() / "auth" / f"{self.cookie_platform}-cookies.txt"
        job = JobRecord(kind="cookie_export", label="Tạo cookies.txt từ trình duyệt", status="running")
        self.project.jobs.append(job)
        self.active_job = job
        worker = DownloadWorker(
            "export_cookies", "", destination, browser, cookie_platform=self.cookie_platform,
        )
        self.active_worker = worker
        worker.completed.connect(self._cookie_exported)
        worker.failed.connect(self._job_failed)
        worker.stage.connect(self._job_stage_changed)
        worker.finished.connect(self._worker_finished)
        self._begin_job_display("Tạo cookies.txt", "Đang chuẩn bị đọc profile", determinate=False)
        self.cancel_job_button.hide()
        worker.start()

    @staticmethod
    def _browser_is_running(browser: str) -> bool:
        process_name = {"chrome": "chrome.exe", "edge": "msedge.exe", "firefox": "firefox.exe"}.get(browser)
        if not process_name or os.name != "nt":
            return False
        creationflags = subprocess.CREATE_NO_WINDOW
        try:
            result = subprocess.run(
                ["tasklist", "/FI", f"IMAGENAME eq {process_name}", "/FO", "CSV", "/NH"],
                capture_output=True, text=True, timeout=5, creationflags=creationflags,
            )
        except (OSError, subprocess.TimeoutExpired):
            return False
        return process_name.lower() in result.stdout.lower()

    def _cookie_exported(self, payload: str):
        path_text, _, count_text = payload.rpartition("|")
        try:
            self._persist_cookie_file(Path(path_text))
        except OSError as error:
            self._job_failed(str(error))
            return
        self.cookie_file_label.setText(f"{self.cookie_platform}-cookies.txt · {count_text} cookie · đã lưu")
        self._sync_cookie_controls()
        if self.active_job:
            self.active_job.status = "completed"
            self.active_job.progress = 100
        self.job_progress.setRange(0, 100)
        self.job_progress.setValue(100)
        self.job_progress.hide()
        self.job_label.setText(f"✓ Đã tạo cookies.txt với {count_text} cookie Douyin")
        self._end_job_display("success", f"Cookie {self.cookie_platform.title()} đã được lọc và lưu cho phiên hiện tại")

    def _persist_cookie_file(self, source: Path):
        destination = (
            Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation))
            / "auth" / f"{self.cookie_platform}-cookies.txt"
        )
        destination.parent.mkdir(parents=True, exist_ok=True)
        if source.resolve() != destination.resolve():
            temporary = destination.with_suffix(".tmp")
            shutil.copy2(source, temporary)
            temporary.replace(destination)
        self.cookie_file_path = str(destination)
        self.cookie_files[self.cookie_platform] = self.cookie_file_path
        self.app_settings.setValue(f"downloader/{self.cookie_platform}_cookie_file", self.cookie_file_path)
        if self.cookie_platform == "douyin":
            self.app_settings.setValue("downloader/cookie_file", self.cookie_file_path)
        self.app_settings.sync()

    def _sync_cookie_controls(self):
        ready = bool(self.cookie_file_path and Path(self.cookie_file_path).is_file())
        self.cookie_controls.setVisible(not ready)
        self.cookie_ready_widget.setVisible(ready)

    def show_cookie_controls(self):
        self.cookie_controls.show()
        self.cookie_ready_widget.hide()

    def cancel_active_job(self):
        # Also cancel a queued hand-off between URL inspection and download.
        # Without this, clicking cancel in that short gap looked like it did nothing.
        self.pending_download_info = None
        self.pending_cookie_browser = None
        self.pending_cookie_file = None
        self.subtitle_pipeline_active = False
        self.subtitle_pipeline_next = None
        if self.active_worker and self.active_worker.isRunning():
            self.cancel_job_button.setEnabled(False)
            if self.job_dialog_cancel:
                self.job_dialog_cancel.setEnabled(False)
            self.job_label.setText("Đang hủy tác vụ…")
            self._job_stage_changed("Đang yêu cầu FFmpeg/downloader dừng an toàn")
            self._append_activity_log("Đã gửi yêu cầu hủy tới tiến trình đang chạy", "CANCEL")
            self.active_worker.requestInterruption()
            return
        self._append_activity_log("Đã hủy tác vụ đang chờ", "CANCEL")
        self._hide_job_dialog()

    def toggle_play(self):
        if not self.current_media_path:
            QMessageBox.information(self, "Chưa có preview", "Hãy import video từ máy trước.")
            return
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def _rights_changed(self, checked):
        self.project.rights_confirmed = checked

    def _mode_changed(self, mode):
        details = {
            "Tiết kiệm": "Dịch local nhanh hơn · ít beam hơn · không phát sinh quota",
            "Cân bằng": "Dịch local cân bằng tốc độ và độ mượt · không phát sinh quota",
            "Chất lượng cao": "Dịch local kỹ hơn · chậm hơn nhưng ưu tiên câu tự nhiên · không phát sinh quota",
            "Tùy chỉnh": "Dịch local theo cấu hình cân bằng hiện tại · không phát sinh quota",
            "Offline": "Dịch local · Không phát sinh quota",
        }
        self.statusBar().showMessage(details.get(mode, details["Offline"]), 5000)

    def run_quality_gate(self):
        if not self.project.asset.path:
            self.quality_items.setText("✕ Chưa có video đầu vào")
            return False
        source = Path(self.project.asset.path)
        exists = source.is_file()
        rights = self.project.rights_confirmed
        cues = self.project.translation_cues or self.project.subtitle_cues
        subtitle_issues = validate_cues(cues, self.project.asset.duration_ms) if cues else []
        cue_timing_issues = 0
        if cues:
            cue_timing_issues = sum(cue.duration_ms < 450 or cue.duration_ms > 12_000 for cue in cues)
        try:
            info = probe_media(source) if exists else None
        except MediaEngineError as error:
            info = None
            media_detail = str(error)
        else:
            media_detail = ""
        estimate = estimate_h264_size_bytes(
            self.project.asset.duration_ms, self.project.asset.width, self.project.asset.height,
        )
        audio_ok = bool(info and info.audio_streams)
        frame_rate_ok = bool(info and 20 <= info.frame_rate <= 60)
        preset_detail = f"{self.export_preset.currentText()} · short {self.short_ratio.currentText()} / {self.short_duration.value()} giây"
        subtitle_status = "✓ Không có phụ đề được chọn" if not cues else (
            "✓ Timeline phụ đề hợp lệ" if not subtitle_issues else f"! {len(subtitle_issues)} cảnh báo phụ đề"
        )
        self.quality_items.setText(
            f"{'✓' if info else '✕'} Tệp nguồn {'đọc được' if info else 'không đọc được'}"
            + (f" · {info.width}×{info.height}" if info else f" · {media_detail}") + "\n"
            + f"{'✓' if self.project.asset.duration_ms else '!'} Thời lượng: {human_duration(self.project.asset.duration_ms)}\n"
            + f"{'✓' if audio_ok else '!'} {'Có' if audio_ok else 'Không có'} track âm thanh\n"
            + f"{'✓' if frame_rate_ok else '!'} Frame rate {'hợp lý' if frame_rate_ok else 'cần xem lại'}"
            + (f" · {info.frame_rate:.3g} fps\n" if info else "\n")
            + f"{subtitle_status}\n"
            + (f"{'!' if cue_timing_issues else '✓'} {cue_timing_issues} cue có thời lượng cần xem lại\n" if cues else "")
            + f"{'✓' if rights else '!'} Xác nhận quyền sử dụng"
            + (" · đã có ghi chú" if self.project.settings.rights_note.strip() else " · chưa có ghi chú") + "\n"
            + f"○ Preset xuất: {preset_detail}\n"
            + f"○ Ước tính video hoàn chỉnh: {human_size(estimate)} (H.264/AAC)"
        )
        return bool(info)

    def require_engine(self, action, engine):
        QMessageBox.information(
            self,
            f"{action} · chưa cấu hình engine",
            f"Giao diện và cấu hình cho “{action}” đã sẵn sàng. Cần nối {engine} để thực thi thật. "
            "Ứng dụng không tạo kết quả giả.",
        )
        self.job_label.setText(f"○ {action}: đang chờ {engine}")

    def _collect_settings(self):
        self.project.settings.source_language = self.source_language.currentText()
        self.project.settings.target_language = self.target_language.currentText()
        self.project.settings.processing_mode = self.processing_mode.currentText()
        self.project.settings.tts_style = self.tts_style.currentData() or "natural"
        self.project.settings.subtitles_enabled = self.subtitles_enabled.isChecked()
        self.project.settings.dubbing_enabled = self.dubbing_enabled.isChecked()
        self.project.settings.subtitle_position = self.subtitle_position.currentText()
        self.project.settings.subtitle_style = self.subtitle_style.currentText()
        self.project.settings.edit_aspect_ratio = self.edit_controls["Tỷ lệ khung hình"].currentText()
        self.project.settings.edit_speed = self.edit_speed.value()
        self.project.settings.edit_frame = self.edit_controls["Khung / nền"].currentText()
        self.project.settings.edit_color = self.edit_controls["Màu sắc"].currentText()
        self.project.settings.old_subtitle_mode = self.subtitle_old_mode.currentText()
        self.project.settings.audio_mode = self.edit_audio_mode.currentText()
        self.project.settings.replacement_audio_fit = self.replacement_audio_fit.currentText()
        self.project.settings.short_duration_seconds = self.short_duration.value()
        self.project.settings.short_aspect_ratio = self.short_ratio.currentText()
        self.project.settings.performance_profile = self.performance_profile.currentData() or "weak"
        self.project.settings.stt_segment_seconds = getattr(self, "stt_segment_seconds", 600)
        self.project.settings.export_preset = self.export_preset.currentText()
        self.project.settings.rights_note = self.rights_note.text().strip()

    def import_srt(self):
        selected, _ = QFileDialog.getOpenFileName(self, "Import phụ đề", "", "SubRip Subtitle (*.srt)")
        if not selected:
            return
        try:
            cues = load_srt(Path(selected))
        except (OSError, ValueError) as error:
            QMessageBox.critical(self, "Không thể đọc phụ đề", str(error))
            return
        if not cues:
            QMessageBox.warning(self, "Phụ đề trống", "Không tìm thấy cue SRT hợp lệ trong tệp.")
            return
        self.project.subtitle_cues = cues
        self.project.translation_cues = []
        self.project.translation_language = ""
        if "Lời thoại" not in self.project.completed_steps:
            self.project.completed_steps.append("Lời thoại")
        self._refresh_subtitle_table()
        self._refresh_translation_table()
        self.job_label.setText(f"✓ Import SRT hoàn tất · {len(cues)} cue")
        self.statusBar().showMessage(f"Đã import {len(cues)} cue phụ đề", 6000)

    def export_srt(self):
        self._sync_cues_from_table()
        translated = [cue for cue in self.project.translation_cues if cue.text.strip()]
        cues = translated or self.project.subtitle_cues
        if not cues:
            QMessageBox.information(self, "Chưa có phụ đề", "Hãy import hoặc thêm cue trước khi xuất.")
            return
        language_suffix = "vi" if self.project.translation_language == "Tiếng Việt" else "en" if self.project.translation_language == "Tiếng Anh" else "original"
        selected, _ = QFileDialog.getSaveFileName(self, "Xuất phụ đề SRT", f"subtitles-{language_suffix}.srt", "SubRip Subtitle (*.srt)")
        if not selected:
            return
        try:
            Path(selected).write_text(serialize_srt(cues), encoding="utf-8-sig")
        except OSError as error:
            QMessageBox.critical(self, "Không thể xuất phụ đề", str(error))
            return
        self.statusBar().showMessage(f"Đã xuất phụ đề: {Path(selected).name}", 6000)

    def add_subtitle_cue(self):
        from .models import SubtitleCue

        last_end = self.project.subtitle_cues[-1].end_ms if self.project.subtitle_cues else 0
        self.project.subtitle_cues.append(SubtitleCue(last_end, last_end + 2000, "Nhập nội dung…", "manual"))
        self._refresh_subtitle_table()
        self.subtitle_table.editItem(self.subtitle_table.item(self.subtitle_table.rowCount() - 1, 3))

    def _refresh_subtitle_table(self):
        if not hasattr(self, "subtitle_table"):
            return
        self.subtitle_table.blockSignals(True)
        cues = self.project.subtitle_cues
        translated = self.project.translation_cues
        translation_column = 4 if self.project.translation_language == "Tiếng Việt" else 5
        self.subtitle_table.setRowCount(len(cues))
        for row, cue in enumerate(cues):
            number = QTableWidgetItem(str(row + 1))
            number.setFlags(number.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.subtitle_table.setItem(row, 0, number)
            self.subtitle_table.setItem(row, 1, QTableWidgetItem(ms_to_timestamp(cue.start_ms)))
            self.subtitle_table.setItem(row, 2, QTableWidgetItem(ms_to_timestamp(cue.end_ms)))
            self.subtitle_table.setItem(row, 3, QTableWidgetItem(cue.text.replace("\n", " ⏎ ")))
            self.subtitle_table.setItem(row, 4, QTableWidgetItem(""))
            self.subtitle_table.setItem(row, 5, QTableWidgetItem(""))
            if row < len(translated):
                self.subtitle_table.setItem(row, translation_column, QTableWidgetItem(translated[row].text.replace("\n", " ⏎ ")))
        self.subtitle_table.blockSignals(False)
        issues = validate_cues(cues, self.project.asset.duration_ms)
        missing_translation = self._translation_missing_count()
        if cues:
            summary = f"{len(cues)} cue · {len(issues)} cảnh báo"
            if missing_translation:
                summary += f" · thiếu {missing_translation} bản dịch, hãy tạo lại"
            else:
                summary += f" · {issues[0]}" if issues else " · Timeline hợp lệ"
            self.subtitle_summary.setText(summary)
        else:
            self.subtitle_summary.setText("Chưa có cue. Import SRT hoặc thêm thủ công.")

    def _subtitle_table_changed(self, _item):
        if _item.column() in {4, 5}:
            self.project.translation_language = "Tiếng Việt" if _item.column() == 4 else "Tiếng Anh"
            self._translation_table_changed(_item)
            return
        self._sync_cues_from_table()
        issues = validate_cues(self.project.subtitle_cues, self.project.asset.duration_ms)
        self.subtitle_summary.setText(f"{len(self.project.subtitle_cues)} cue · {len(issues)} cảnh báo" + (f" · {issues[0]}" if issues else " · Timeline hợp lệ"))

    def _sync_cues_from_table(self):
        from .models import SubtitleCue

        cues = []
        for row in range(self.subtitle_table.rowCount()):
            start_item = self.subtitle_table.item(row, 1)
            end_item = self.subtitle_table.item(row, 2)
            text_item = self.subtitle_table.item(row, 3)
            if not (start_item and end_item and text_item):
                continue
            parsed = parse_srt(f"1\n{start_item.text()} --> {end_item.text()}\n{text_item.text().replace(' ⏎ ', chr(10))}")
            if parsed:
                parsed[0].source = "edited"
                cues.append(parsed[0])
        self.project.subtitle_cues = cues

    def save_project(self):
        self._collect_settings()
        if self.project_path is None:
            default = f"{self.project.name}.videoagent.json"
            selected, _ = QFileDialog.getSaveFileName(self, "Lưu dự án", default, "Video Agent Project (*.videoagent.json)")
            if not selected:
                return
            self.project_path = Path(selected)
        try:
            self.project.save(self.project_path)
            self.statusBar().showMessage(f"Đã lưu dự án: {self.project_path.name}", 5000)
        except OSError as error:
            QMessageBox.critical(self, "Không thể lưu dự án", str(error))

    def autosave(self):
        if self.project_path:
            self._collect_settings()
            try:
                self.project.save(self.project_path)
            except OSError:
                pass

    def open_project(self):
        selected, _ = QFileDialog.getOpenFileName(self, "Mở dự án", "", "Video Agent Project (*.videoagent.json)")
        if not selected:
            return
        try:
            project = Project.load(Path(selected))
        except (OSError, ValueError, TypeError) as error:
            QMessageBox.critical(self, "Không thể mở dự án", str(error))
            return
        self.project = project
        self.project_path = Path(selected)
        resumed = 0
        for job in self.project.jobs:
            if job.status in {"running", "pending"}:
                job.status = "paused"
                job.stage = "Đã tạm dừng sau khi ứng dụng đóng; có thể chạy lại an toàn."
                resumed += 1
        for item in self.project.queue_items:
            if item.status == "running":
                item.status = "paused"
                item.error = "Đã tạm dừng sau khi ứng dụng đóng; hãy chạy lại hàng đợi."
                resumed += 1
        self.current_media_path = project.asset.path if Path(project.asset.path).exists() else ""
        if self.current_media_path:
            self.player.setSource(QUrl.fromLocalFile(self.current_media_path))
        self._sync_from_project()
        message = "Đã mở dự án"
        if resumed:
            message += f" · {resumed} tác vụ dở dang đã chuyển sang tạm dừng"
            self.autosave()
        self.statusBar().showMessage(message, 7000)

    def new_project(self):
        if self.active_worker and self.active_worker.isRunning():
            QMessageBox.information(self, "Đang có tác vụ", "Hãy hủy hoặc chờ tác vụ hiện tại trước khi tạo dự án mới.")
            return
        answer = QMessageBox.question(self, "Dự án mới", "Tạo dự án mới? Hãy lưu thay đổi hiện tại nếu cần.")
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.player.stop()
        self.player.setSource(QUrl())
        self.project = Project()
        self.project_path = None
        self.current_media_path = ""
        self.url_input.clear()
        self._sync_from_project()
        self.select_step(0)

    def closeEvent(self, event: QCloseEvent):
        if self.active_worker and self.active_worker.isRunning():
            answer = QMessageBox.question(self, "Tác vụ đang chạy", "Hủy tác vụ đang chạy và đóng ứng dụng?")
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self.active_worker.requestInterruption()
            self.active_worker.wait(5000)
            if self.active_job and self.active_job.status == "running":
                self.active_job.status = "paused"
                self.active_job.stage = "Đã tạm dừng khi đóng ứng dụng"
        self.autosave()
        self.player.stop()
        event.accept()


def run() -> int:
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    app = QApplication(sys.argv)
    app.setApplicationName("Video Agent Desktop")
    app.setOrganizationName("Video Agent")
    app.setStyleSheet(APP_STYLE)
    window = MainWindow()
    if "--check" in sys.argv:
        required_handlers = (
            "check_url", "confirm_source_download", "start_stt_job",
            "start_translation_job", "start_proxy_job", "start_audio_job",
            "import_srt", "export_srt", "start_hot_discovery", "start_search_discovery",
        )
        missing = [name for name in required_handlers if not callable(getattr(window, name, None))]
        if missing:
            raise RuntimeError(f"UI handlers missing: {', '.join(missing)}")
        capabilities = inspect_capabilities()
        print("Video Agent Desktop: OK")
        print(f"PySide6 UI: OK - {window.pages.count()} workflow steps")
        print(f"UI handlers: OK - {len(required_handlers)} checked")
        print(f"FFmpeg engine: OK - {capabilities.version.splitlines()[0]}")
        print(f"H.264 encoder: {'OK' if capabilities.has_h264 else 'MISSING'}")
        window.close()
        return 0
    window.show()
    return app.exec()
