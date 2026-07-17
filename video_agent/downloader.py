from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from http.cookiejar import MozillaCookieJar
from typing import Callable
from urllib.parse import parse_qs, urlparse

import yt_dlp
from yt_dlp.cookies import extract_cookies_from_browser

from .media_engine import find_ffmpeg


class DownloaderError(RuntimeError):
    pass


SUPPORTED_HOSTS = (
    "douyin.com",
    "iesdouyin.com",
    "bilibili.com",
    "b23.tv",
)

PLATFORM_HOSTS = {
    "douyin": ("douyin.com", "iesdouyin.com"),
    "bilibili": ("bilibili.com", "b23.tv"),
}


@dataclass(frozen=True)
class SourceInfo:
    url: str
    title: str
    uploader: str
    duration_seconds: int
    thumbnail: str
    extractor: str
    platform: str = ""


def validate_source_url(url: str) -> str:
    value = url.strip()
    parsed = urlparse(value)
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in {"http", "https"} or not any(host == item or host.endswith("." + item) for item in SUPPORTED_HOSTS):
        raise DownloaderError("Chỉ hỗ trợ URL công khai từ Douyin hoặc Bilibili.")
    if host.endswith("douyin.com") and parsed.path.rstrip("/") == "/jingxuan":
        modal_id = parse_qs(parsed.query).get("modal_id", [""])[0]
        if modal_id.isdigit():
            return f"https://www.douyin.com/video/{modal_id}"
    return value


def detect_source_platform(url: str) -> str:
    """Return the supported platform name after normalizing the URL."""
    value = validate_source_url(url)
    host = (urlparse(value).hostname or "").lower()
    for platform, domains in PLATFORM_HOSTS.items():
        if any(host == domain or host.endswith("." + domain) for domain in domains):
            return platform
    raise DownloaderError("Không thể nhận diện nền tảng từ URL này.")


class _QuietLogger:
    def info(self, _message):
        pass

    def debug(self, _message):
        pass

    def warning(self, _message):
        pass

    def error(self, _message):
        pass


def _cookie_option(browser: str | None):
    return (browser,) if browser in {"edge", "chrome", "firefox"} else None


def export_platform_cookies(browser: str, destination: Path, platform: str, profile: str | None = None,
                           stage_callback: Callable[[str], None] | None = None) -> tuple[Path, int]:
    if browser not in {"edge", "chrome", "firefox"}:
        raise DownloaderError("Hãy chọn Edge, Chrome hoặc Firefox trước khi tạo cookies.txt.")
    domains = PLATFORM_HOSTS.get(platform)
    if not domains:
        raise DownloaderError("Nền tảng cookie không được hỗ trợ.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if stage_callback:
        stage_callback(f"Đang tìm profile {browser.title()}")
    try:
        if stage_callback:
            stage_callback("Đang đọc và giải mã cookie trình duyệt")
        source_jar = extract_cookies_from_browser(browser, profile=profile, logger=_QuietLogger())
    except (OSError, ValueError, AttributeError) as error:
        raise DownloaderError(_friendly_error(str(error))) from error
    filtered = MozillaCookieJar(str(destination))
    if stage_callback:
        stage_callback("Đang lọc cookie thuộc Douyin")
    for cookie in source_jar:
        domain = (cookie.domain or "").lower()
        if any(domain == item or domain.endswith("." + item) for item in domains):
            filtered.set_cookie(cookie)
    count = len(filtered)
    if count == 0:
        raise DownloaderError("Không tìm thấy cookie Douyin trong profile này. Hãy đăng nhập Douyin bằng đúng trình duyệt/profile.")
    try:
        if stage_callback:
            stage_callback("Đang lưu cookies.txt")
        filtered.save(ignore_discard=True, ignore_expires=True)
    except OSError as error:
        raise DownloaderError(f"Không thể lưu cookies.txt: {error}") from error
    return destination, count


def export_douyin_cookies(browser: str, destination: Path, profile: str | None = None,
                           stage_callback: Callable[[str], None] | None = None) -> tuple[Path, int]:
    """Backward-compatible wrapper used by existing callers and tests."""
    return export_platform_cookies(browser, destination, "douyin", profile, stage_callback)


def inspect_source(url: str, cookie_browser: str | None = None, cookie_file: str | None = None,
                   stage_callback: Callable[[str], None] | None = None) -> SourceInfo:
    value = validate_source_url(url)
    if stage_callback:
        stage_callback("Đang chuẩn hóa và xác thực URL")
    options = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
        "socket_timeout": 20,
        "logger": _QuietLogger(),
    }
    if cookie_option := _cookie_option(cookie_browser):
        options["cookiesfrombrowser"] = cookie_option
    if cookie_file:
        cookie_path = Path(cookie_file)
        if not cookie_path.is_file():
            raise DownloaderError("Không tìm thấy tệp cookies.txt đã chọn.")
        options.pop("cookiesfrombrowser", None)
        options["cookiefile"] = str(cookie_path)
    try:
        if stage_callback:
            stage_callback("Đang kết nối nguồn và đọc metadata")
        with yt_dlp.YoutubeDL(options) as downloader:
            info = downloader.extract_info(value, download=False)
    except yt_dlp.utils.DownloadError as error:
        raise DownloaderError(_friendly_error(str(error))) from error
    if not info:
        raise DownloaderError("Không đọc được metadata từ liên kết.")
    return SourceInfo(
        url=info.get("webpage_url") or value,
        title=info.get("title") or "Video không có tiêu đề",
        uploader=info.get("uploader") or info.get("channel") or "Không rõ",
        duration_seconds=int(info.get("duration") or 0),
        thumbnail=info.get("thumbnail") or "",
        extractor=info.get("extractor_key") or info.get("extractor") or "",
        platform=detect_source_platform(value),
    )


def download_video(
    url: str,
    output_directory: Path,
    progress_callback: Callable[[int], None] | None = None,
    is_cancelled: Callable[[], bool] | None = None,
    cookie_browser: str | None = None,
    cookie_file: str | None = None,
    stage_callback: Callable[[str], None] | None = None,
    max_height: int = 1080,
) -> Path:
    value = validate_source_url(url)
    output_directory.mkdir(parents=True, exist_ok=True)

    def hook(data):
        if is_cancelled and is_cancelled():
            raise yt_dlp.utils.DownloadCancelled("Tác vụ đã bị hủy")
        if data.get("status") == "downloading":
            if stage_callback:
                stage_callback("Đang tải dữ liệu video/audio")
            total = data.get("total_bytes") or data.get("total_bytes_estimate") or 0
            downloaded = data.get("downloaded_bytes") or 0
            if total and progress_callback:
                progress_callback(min(99, int(downloaded * 100 / total)))
        elif data.get("status") == "finished" and progress_callback:
            progress_callback(99)

    def postprocessor_hook(data):
        if stage_callback and data.get("status") in {"started", "processing"}:
            stage_callback("Đang ghép và hoàn thiện tệp bằng FFmpeg")

    options = {
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "restrictfilenames": True,
        "format": f"bv*[height<={max_height}]+ba/b[height<={max_height}]/b",
        "merge_output_format": "mp4",
        "outtmpl": str(output_directory / "source.%(ext)s"),
        "ffmpeg_location": find_ffmpeg(),
        "progress_hooks": [hook],
        "postprocessor_hooks": [postprocessor_hook],
        "retries": 3,
        "fragment_retries": 3,
        "continuedl": True,
        "logger": _QuietLogger(),
    }
    if cookie_option := _cookie_option(cookie_browser):
        options["cookiesfrombrowser"] = cookie_option
    if cookie_file:
        cookie_path = Path(cookie_file)
        if not cookie_path.is_file():
            raise DownloaderError("Không tìm thấy tệp cookies.txt đã chọn.")
        options.pop("cookiesfrombrowser", None)
        options["cookiefile"] = str(cookie_path)
    try:
        if stage_callback:
            stage_callback("Đang chuẩn bị định dạng tải")
        with yt_dlp.YoutubeDL(options) as downloader:
            info = downloader.extract_info(value, download=True)
            prepared = Path(downloader.prepare_filename(info))
    except yt_dlp.utils.DownloadCancelled as error:
        raise DownloaderError("Tác vụ đã bị hủy") from error
    except yt_dlp.utils.DownloadError as error:
        raise DownloaderError(_friendly_error(str(error))) from error
    candidates = [prepared.with_suffix(".mp4"), prepared]
    candidates.extend(sorted(output_directory.glob("source.*")))
    result = next((path for path in candidates if path.is_file() and path.suffix != ".part"), None)
    if not result:
        raise DownloaderError("Tải xong nhưng không tìm thấy tệp đầu ra.")
    if progress_callback:
        progress_callback(100)
    return result


def _friendly_error(message: str) -> str:
    lower = message.lower()
    if "dpapi" in lower or "app-bound" in lower:
        return (
            "Windows/Chrome không cho ứng dụng giải mã cookie bằng DPAPI. "
            "Hãy dùng Firefox, thử Edge, hoặc chọn cookies.txt đã xuất từ trình duyệt."
        )
    if "could not copy" in lower and "cookie database" in lower:
        return "Trình duyệt đang khóa cookie database. Hãy đóng hoàn toàn trình duyệt (kể cả tiến trình chạy nền) rồi thử lại."
    if "could not find" in lower and "cookies database" in lower:
        return "Không tìm thấy cơ sở dữ liệu cookie của trình duyệt đã chọn. Hãy chọn đúng trình duyệt hoặc dùng cookies.txt."
    if ("failed to decrypt" in lower or "failed to load cookies" in lower or "permission denied" in lower) and "cookie" in lower:
        return "Không thể đọc/giải mã cookie trình duyệt. Hãy đóng trình duyệt rồi thử lại, hoặc dùng cookies.txt."
    if "login" in lower or "cookie" in lower:
        return "Douyin yêu cầu cookie mới. Hãy đăng nhập lại trong trình duyệt đã chọn hoặc dùng cookies.txt mới."
    if "unsupported url" in lower:
        return "Phiên bản downloader hiện tại chưa đọc được URL này."
    if "timed out" in lower or "unable to download" in lower:
        return "Không thể kết nối tới nguồn. Hãy kiểm tra mạng hoặc thử lại sau."
    return message[-1200:]
