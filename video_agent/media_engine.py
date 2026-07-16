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
    return process.returncode or 0, process.stderr.read() if process.stderr else ""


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
