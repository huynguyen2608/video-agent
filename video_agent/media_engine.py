from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import json
import os
from pathlib import Path
import shutil
import subprocess
from typing import Callable

import av
import imageio_ffmpeg

# AAC streams with priming/skipped samples can emit a harmless libav warning
# during probing. Keep launcher output focused on actionable failures.
try:
    av.logging.set_level(av.logging.ERROR)
except (AttributeError, RuntimeError):
    pass


class MediaEngineError(RuntimeError):
    pass


@dataclass(frozen=True)
class MediaInfo:
    duration_ms: int
    width: int
    height: int
    frame_rate: float
    video_codec: str
    audio_codec: str
    audio_channels: int
    sample_rate: int
    container_format: str
    video_streams: int
    audio_streams: int
    subtitle_streams: int


@dataclass(frozen=True)
class EngineCapabilities:
    executable: str
    version: str
    encoders: frozenset[str]
    filters: frozenset[str]

    @property
    def has_h264(self) -> bool:
        return bool({"libx264", "h264_nvenc", "h264_qsv", "h264_amf"} & self.encoders)


def estimate_h264_size_bytes(duration_ms: int, width: int, height: int) -> int:
    """Conservative local estimate used for the export quality gate."""
    seconds = max(1, duration_ms / 1000)
    pixels = max(640 * 360, max(1, width) * max(1, height))
    video_bits_per_second = min(8_000_000, max(900_000, int(pixels * 2.2)))
    return int(seconds * (video_bits_per_second + 160_000) / 8)


def find_ffmpeg() -> str:
    configured = os.environ.get("VIDEO_AGENT_FFMPEG", "").strip()
    candidates = [configured, shutil.which("ffmpeg") or ""]
    try:
        candidates.append(imageio_ffmpeg.get_ffmpeg_exe())
    except RuntimeError:
        pass
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return str(Path(candidate).resolve())
    raise MediaEngineError("Không tìm thấy FFmpeg. Hãy cài imageio-ffmpeg hoặc đặt VIDEO_AGENT_FFMPEG.")


def _run(arguments: list[str], timeout: int = 30) -> subprocess.CompletedProcess[str]:
    startupinfo = None
    creationflags = 0
    if os.name == "nt":
        creationflags = subprocess.CREATE_NO_WINDOW
    try:
        return subprocess.run(
            arguments,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            creationflags=creationflags,
            startupinfo=startupinfo,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise MediaEngineError(str(error)) from error


def _run_progress_job(
    arguments: list[str],
    duration_ms: int,
    progress_callback: Callable[[int], None] | None = None,
    is_cancelled: Callable[[], bool] | None = None,
) -> tuple[int, str]:
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    command = arguments[:-1] + ["-progress", "pipe:1", "-nostats", arguments[-1]]
    try:
        process = subprocess.Popen(
            command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            encoding="utf-8", errors="replace", creationflags=creationflags,
        )
    except OSError as error:
        raise MediaEngineError(str(error)) from error
    assert process.stdout is not None
    while True:
        if is_cancelled and is_cancelled():
            process.terminate()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()
            return -1, "Tác vụ đã bị hủy"
        line = process.stdout.readline()
        if line:
            key, _, value = line.strip().partition("=")
            if key in {"out_time_ms", "out_time_us"} and duration_ms > 0:
                try:
                    elapsed_ms = int(value) // 1000
                    if progress_callback:
                        progress_callback(min(99, max(0, int(elapsed_ms * 100 / duration_ms))))
                except ValueError:
                    pass
            elif key == "progress" and value == "end" and progress_callback:
                progress_callback(100)
        if process.poll() is not None:
            break
    error = process.stderr.read() if process.stderr else ""
    if process.stdout:
        process.stdout.close()
    if process.stderr:
        process.stderr.close()
    return process.returncode or 0, error


def inspect_capabilities() -> EngineCapabilities:
    executable = find_ffmpeg()
    version_result = _run([executable, "-hide_banner", "-version"])
    if version_result.returncode != 0:
        raise MediaEngineError(version_result.stderr.strip() or "FFmpeg không thể khởi động")
    version_line = version_result.stdout.splitlines()[0] if version_result.stdout else "FFmpeg không rõ phiên bản"
    encoder_result = _run([executable, "-hide_banner", "-encoders"])
    filter_result = _run([executable, "-hide_banner", "-filters"])
    encoders = frozenset(
        parts[1]
        for line in encoder_result.stdout.splitlines()
        if len(parts := line.split()) >= 2 and parts[0][0] not in "-=."
    )
    filters = frozenset(
        parts[1]
        for line in filter_result.stdout.splitlines()
        if len(parts := line.split()) >= 3 and "->" in parts[2]
    )
    return EngineCapabilities(executable, version_line, encoders, filters)


def probe_media(path: Path) -> MediaInfo:
    if not path.is_file():
        raise MediaEngineError(f"Tệp không tồn tại: {path}")
    try:
        with av.open(str(path)) as container:
            video_streams = list(container.streams.video)
            audio_streams = list(container.streams.audio)
            subtitle_streams = list(container.streams.subtitles)
            video = video_streams[0] if video_streams else None
            audio = audio_streams[0] if audio_streams else None
            duration_ms = int(container.duration / 1000) if container.duration else 0
            if not duration_ms and video and video.duration is not None and video.time_base is not None:
                duration_ms = int(float(video.duration * video.time_base) * 1000)
            rate = float(video.average_rate) if video and video.average_rate else 0.0
            return MediaInfo(
                duration_ms=duration_ms,
                width=int(video.codec_context.width) if video else 0,
                height=int(video.codec_context.height) if video else 0,
                frame_rate=rate,
                video_codec=video.codec_context.name if video else "",
                audio_codec=audio.codec_context.name if audio else "",
                audio_channels=audio.codec_context.channels if audio else 0,
                sample_rate=audio.codec_context.sample_rate if audio else 0,
                container_format=container.format.name or "",
                video_streams=len(video_streams),
                audio_streams=len(audio_streams),
                subtitle_streams=len(subtitle_streams),
            )
    except (av.error.FFmpegError, OSError, ValueError) as error:
        raise MediaEngineError(f"Không thể phân tích media: {error}") from error


def create_proxy(source: Path, destination: Path, max_height: int = 720, duration_ms: int = 0,
                 progress_callback: Callable[[int], None] | None = None,
                 is_cancelled: Callable[[], bool] | None = None) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    executable = find_ffmpeg()
    command = [
        executable, "-hide_banner", "-loglevel", "error", "-y", "-i", str(source),
        "-vf", f"scale=-2:'min({max_height},ih)'",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "28",
        "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(destination),
    ]
    return_code, error = _run_progress_job(command, duration_ms, progress_callback, is_cancelled)
    if return_code != 0 or not destination.is_file():
        destination.unlink(missing_ok=True)
        raise MediaEngineError(error[-3000:] or "Không thể tạo proxy")
    return destination


def extract_audio(source: Path, destination: Path, sample_rate: int = 16000, duration_ms: int = 0,
                  progress_callback: Callable[[int], None] | None = None,
                  is_cancelled: Callable[[], bool] | None = None) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    executable = find_ffmpeg()
    command = [
        executable, "-hide_banner", "-loglevel", "error", "-y", "-i", str(source),
        "-vn", "-ac", "1", "-ar", str(sample_rate), "-c:a", "pcm_s16le", str(destination),
    ]
    return_code, error = _run_progress_job(command, duration_ms, progress_callback, is_cancelled)
    if return_code != 0 or not destination.is_file():
        destination.unlink(missing_ok=True)
        raise MediaEngineError(error[-3000:] or "Không thể tách audio")
    return destination


def split_audio_segments(source: Path, destination_directory: Path, segment_seconds: int = 900,
                         duration_ms: int = 0, progress_callback: Callable[[int], None] | None = None,
                         is_cancelled: Callable[[], bool] | None = None) -> list[Path]:
    """Split PCM audio for resumable local STT without changing source media."""
    if segment_seconds < 1:
        raise MediaEngineError("Mỗi đoạn STT phải dài ít nhất 1 giây")
    destination_directory.mkdir(parents=True, exist_ok=True)
    for old_part in destination_directory.glob("part-*.wav"):
        old_part.unlink(missing_ok=True)
    executable = find_ffmpeg()
    pattern = destination_directory / "part-%03d.wav"
    command = [
        executable, "-hide_banner", "-loglevel", "error", "-y", "-i", str(source), "-vn",
        "-f", "segment", "-segment_time", str(segment_seconds), "-reset_timestamps", "1",
        "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(pattern),
    ]
    return_code, error = _run_progress_job(command, duration_ms, progress_callback, is_cancelled)
    parts = sorted(destination_directory.glob("part-*.wav"))
    if return_code != 0 or not parts:
        for part in parts:
            part.unlink(missing_ok=True)
        raise MediaEngineError(error[-3000:] or "Không thể chia audio thành các đoạn STT")
    return parts


def burn_ass_subtitles(source: Path, ass_path: Path, destination: Path, duration_ms: int = 0,
                       progress_callback: Callable[[int], None] | None = None,
                       is_cancelled: Callable[[], bool] | None = None) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    executable = find_ffmpeg()
    filter_path = str(ass_path.resolve()).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")
    command = [
        executable, "-hide_banner", "-loglevel", "error", "-y", "-i", str(source),
        "-vf", f"ass='{filter_path}'", "-c:v", "libx264", "-preset", "veryfast", "-crf", "22",
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(destination),
    ]
    return_code, error = _run_progress_job(command, duration_ms, progress_callback, is_cancelled)
    if return_code != 0 or not destination.is_file():
        destination.unlink(missing_ok=True)
        raise MediaEngineError(error[-3000:] or "Không thể render preview phụ đề")
    return destination


def build_timed_audio_track(segment_paths: list[Path], start_times_ms: list[int], destination: Path,
                            duration_ms: int, progress_callback: Callable[[int], None] | None = None,
                            is_cancelled: Callable[[], bool] | None = None) -> Path:
    if not segment_paths or len(segment_paths) != len(start_times_ms):
        raise MediaEngineError("Danh sách audio lồng tiếng không hợp lệ")
    destination.parent.mkdir(parents=True, exist_ok=True)
    executable = find_ffmpeg()
    # One pass avoids re-encoding the entire timeline several times. Windows
    # command lines remain safe below 120 short WAV inputs; larger projects are
    # still split to stay well below the command-line and RAM limits.
    def mix(paths: list[Path], delays: list[int] | None, output: Path, callback) -> tuple[int, str]:
        command = [executable, "-hide_banner", "-loglevel", "error", "-y"]
        for path in paths:
            command.extend(["-i", str(path)])
        filters, streams = [], []
        for index, start_ms in enumerate(delays or [0] * len(paths)):
            name = f"v{index}"
            filters.append(f"[{index}:a]adelay={max(0, start_ms)}:all=1[{name}]")
            streams.append(f"[{name}]")
        filters.append(f"{''.join(streams)}amix=inputs={len(streams)}:normalize=0,apad[mix]")
        command.extend([
            "-filter_complex", ";".join(filters), "-map", "[mix]", "-t", f"{duration_ms / 1000:.3f}",
            "-c:a", "aac", "-b:a", "160k", str(output),
        ])
        return _run_progress_job(command, duration_ms, callback, is_cancelled)

    group_size = 120
    if len(segment_paths) <= group_size:
        return_code, error = mix(segment_paths, start_times_ms, destination, progress_callback)
    else:
        part_directory = destination.parent / "mix-parts"
        part_directory.mkdir(parents=True, exist_ok=True)
        parts: list[Path] = []
        groups = list(range(0, len(segment_paths), group_size))
        return_code, error = 0, ""
        for group_index, offset in enumerate(groups):
            if is_cancelled and is_cancelled():
                raise MediaEngineError("Tác vụ đã bị hủy")
            part = part_directory / f"mix-{group_index:03d}.m4a"
            part.unlink(missing_ok=True)
            upper = min(offset + group_size, len(segment_paths))
            progress_start = int(group_index * 80 / len(groups))
            progress_span = max(1, int(80 / len(groups)))
            return_code, error = mix(
                segment_paths[offset:upper], start_times_ms[offset:upper], part,
                lambda value, start=progress_start, span=progress_span: progress_callback and progress_callback(start + int(value * span / 100)),
            )
            if return_code != 0 or not part.is_file():
                break
            parts.append(part)
        if return_code == 0:
            return_code, error = mix(
                parts, None, destination,
                lambda value: progress_callback and progress_callback(80 + int(value * 0.2)),
            )
        for part in parts:
            part.unlink(missing_ok=True)
    if return_code != 0 or not destination.is_file():
        destination.unlink(missing_ok=True)
        raise MediaEngineError(error[-3000:] or "Không thể trộn audio lồng tiếng")
    return destination


def mux_dubbed_video(source: Path, audio_track: Path, destination: Path, duration_ms: int = 0,
                     progress_callback: Callable[[int], None] | None = None,
                     is_cancelled: Callable[[], bool] | None = None) -> Path:
    destination.parent.mkdir(parents=True, exist_ok=True)
    executable = find_ffmpeg()
    command = [
        executable, "-hide_banner", "-loglevel", "error", "-y", "-i", str(source), "-i", str(audio_track),
        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
        "-movflags", "+faststart", "-shortest", str(destination),
    ]
    return_code, error = _run_progress_job(command, duration_ms, progress_callback, is_cancelled)
    if return_code != 0 or not destination.is_file():
        destination.unlink(missing_ok=True)
        raise MediaEngineError(error[-3000:] or "Không thể ghép lồng tiếng vào video")
    return destination


def _ass_filter_path(path: Path) -> str:
    return str(path.resolve()).replace("\\", "/").replace(":", r"\:").replace("'", r"\'")


def render_edited_video(
    source: Path,
    destination: Path,
    *,
    aspect_ratio: str = "Giữ nguyên",
    speed: str = "1.0×",
    frame: str = "Không",
    color: str = "Gốc",
    subtitle_ass: Path | None = None,
    logo_file: Path | None = None,
    logo_x: int = 24,
    logo_y: int = 24,
    logo_width: int = 120,
    logo_height: int = 60,
    old_subtitle_mode: str = "Không che phụ đề cũ",
    audio_mode: str = "Giữ âm thanh gốc",
    replacement_audio_path: str = "",
    replacement_audio_fit: str = "Cắt cuối",
    preserve_landscape: bool = False,
    max_duration_seconds: int | None = None,
    duration_ms: int = 0,
    progress_callback: Callable[[int], None] | None = None,
    is_cancelled: Callable[[], bool] | None = None,
) -> Path:
    """Render a legally editorial transformation and optional ASS subtitles."""
    if not source.is_file():
        raise MediaEngineError(f"Tệp nguồn không tồn tại: {source}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    filters: list[str] = []
    targets = {
        "9:16": (720, 1280),
        "1:1": (1080, 1080),
        "16:9": (1280, 720),
    }
    if aspect_ratio in targets:
        width, height = targets[aspect_ratio]
        try:
            source_info = probe_media(source)
            source_is_landscape = source_info.width > source_info.height
        except MediaEngineError:
            source_is_landscape = False
        if preserve_landscape and source_is_landscape and height > width:
            # Short vertical exports retain every part of a horizontal source.
            # Black padding above/below is preferable to cutting the left/right
            # side of dialogue, titles, and important on-screen content.
            filters.append(
                f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
                f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black"
            )
        else:
            filters.append(f"scale={width}:{height}:force_original_aspect_ratio=increase,crop={width}:{height}")
    if old_subtitle_mode == "Mask nền":
        filters.append("drawbox=x=0:y=ih*0.78:w=iw:h=ih*0.22:color=black@0.78:t=fill")
    elif old_subtitle_mode == "Làm mờ":
        # Keep a single linear FFmpeg filter chain so it composes safely with crop/frame/color.
        filters.append("boxblur=luma_radius=2:luma_power=1")
    if frame == "Khung sáng":
        filters.append("pad=iw+48:ih+48:24:24:color=white")
    elif frame == "Khung tối":
        filters.append("pad=iw+48:ih+48:24:24:color=black")
    if color == "Sáng":
        filters.append("eq=brightness=0.06:saturation=1.05")
    elif color == "Ấm":
        filters.append("colorbalance=rs=.06:gs=.02:bs=-.04")
    elif color == "Lạnh":
        filters.append("colorbalance=rs=-.04:gs=.01:bs=.06")
    elif color == "Tự cân bằng":
        filters.append("eq=contrast=1.04:saturation=1.05")
    try:
        speed_factor = float(speed) if isinstance(speed, (int, float)) else float(str(speed).replace("×", "").strip())
    except (TypeError, ValueError):
        speed_factor = 1.0
    speed_factor = min(2.0, max(0.5, speed_factor))
    if speed_factor != 1.0:
        filters.append(f"setpts=PTS/{speed_factor}")
    if subtitle_ass and subtitle_ass.is_file():
        filters.append(f"ass='{_ass_filter_path(subtitle_ass)}'")
    executable = find_ffmpeg()
    has_logo = bool(logo_file and logo_file.is_file())
    replacement_audio = Path(replacement_audio_path) if replacement_audio_path else None
    has_replacement_audio = bool(replacement_audio and replacement_audio.is_file())
    command = [executable, "-hide_banner", "-loglevel", "error", "-y", "-i", str(source)]
    if has_logo:
        command.extend(["-loop", "1", "-i", str(logo_file)])
    if has_replacement_audio:
        if replacement_audio_fit == "Lặp nhạc":
            command.extend(["-stream_loop", "-1"])
        command.extend(["-i", str(replacement_audio)])
    if max_duration_seconds:
        command.extend(["-t", str(max_duration_seconds)])
    elif has_replacement_audio and duration_ms:
        # A longer replacement track must never make the exported video longer
        # than the source. Short tracks simply leave silence after they end.
        command.extend(["-t", f"{duration_ms / 1000:.3f}"])
    replacement_audio_index = 1 + int(has_logo)
    if has_logo:
        base = ",".join(filters) if filters else "null"
        width = max(24, int(logo_width))
        height = max(24, int(logo_height))
        x = max(0, int(logo_x))
        y = max(0, int(logo_y))
        command.extend([
            "-filter_complex",
            f"[0:v]{base}[base];[1:v]scale={width}:{height}[cover];[base][cover]overlay={x}:{y}:eof_action=pass[v]",
            "-map", "[v]",
        ])
    elif filters:
        command.extend(["-vf", ",".join(filters)])
    if has_replacement_audio:
        command.extend(["-map", "0:v:0", "-map", f"{replacement_audio_index}:a:0"] if not has_logo else ["-map", f"{replacement_audio_index}:a:0"])
    elif has_logo:
        command.extend(["-map", "0:a?"])
    if speed_factor != 1.0 and (audio_mode != "Xóa âm thanh" or has_replacement_audio):
        command.extend(["-af", f"atempo={speed_factor}"])
    command.extend(["-c:v", "libx264", "-preset", "veryfast", "-crf", "22"])
    if audio_mode == "Xóa âm thanh" and not has_replacement_audio:
        command.append("-an")
    else:
        command.extend(["-c:a", "aac", "-b:a", "160k"])
    command.extend(["-movflags", "+faststart", str(destination)])
    expected_duration = duration_ms
    if max_duration_seconds:
        expected_duration = min(duration_ms, max_duration_seconds * 1000) if duration_ms else max_duration_seconds * 1000
    if speed_factor != 1.0 and expected_duration:
        expected_duration = int(expected_duration / speed_factor)
    return_code, error = _run_progress_job(command, expected_duration, progress_callback, is_cancelled)
    if return_code != 0 or not destination.is_file():
        destination.unlink(missing_ok=True)
        raise MediaEngineError(error[-3000:] or "Không thể render video đã biên tập")
    return destination
