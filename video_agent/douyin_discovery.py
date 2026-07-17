"""Public Douyin discovery snapshots used by the desktop source page.

The module deliberately keeps discovery separate from media downloading.  It
only fetches public metadata with the user's normal session cookie and writes
portable JSONL snapshots; a selected video is passed to the existing yt-dlp
adapter afterwards.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from http.cookiejar import MozillaCookieJar
import json
from pathlib import Path
import time
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


class DiscoveryError(RuntimeError):
    """A user-facing discovery failure."""


USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/139.0.0.0 Safari/537.36"
)
BASE_URL = "https://www.douyin.com"


@dataclass(frozen=True)
class DiscoveryItem:
    kind: str
    title: str
    author: str = ""
    likes: int = 0
    published_at: str = ""
    url: str = ""
    cover_url: str = ""
    aweme_id: str = ""
    hot_value: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class DiscoverySnapshot:
    kind: str
    items: list[DiscoveryItem]
    path: Path
    keyword: str = ""


class XBogusSigner:
    """Small X-Bogus query signer for the public web endpoints.

    Algorithm attribution: Douyin_TikTok_Download_API, Apache-2.0.  The
    corresponding notice is included in THIRD_PARTY_NOTICES.md.
    """

    _nibbles = [None] * 48 + list(range(10)) + [None] * 39 + list(range(10, 16))
    _alphabet = "Dkdpgh4ZKsQB80/Mfvw36XI1R25-WUAlEi7NLboqYTOPuzmFjJnryx9HVGcaStCe="

    def __init__(self, user_agent: str = USER_AGENT):
        self.user_agent = user_agent

    @classmethod
    def _hex_bytes(cls, value: str) -> list[int]:
        return [(cls._nibbles[ord(value[index])] << 4) | cls._nibbles[ord(value[index + 1])]
                for index in range(0, len(value), 2)]

    @classmethod
    def _string_bytes(cls, value: str) -> list[int]:
        return [ord(char) for char in value] if len(value) > 32 else cls._hex_bytes(value)

    @staticmethod
    def _md5(value: list[int]) -> str:
        import hashlib

        digest = hashlib.md5()
        digest.update(bytes(value))
        return digest.hexdigest()

    @staticmethod
    def _rc4(key: bytes, data: bytes) -> bytearray:
        values = list(range(256))
        cursor = 0
        for index in range(256):
            cursor = (cursor + values[index] + key[index % len(key)]) % 256
            values[index], values[cursor] = values[cursor], values[index]
        index = cursor = 0
        encrypted = bytearray()
        for byte in data:
            index = (index + 1) % 256
            cursor = (cursor + values[index]) % 256
            values[index], values[cursor] = values[cursor], values[index]
            encrypted.append(byte ^ values[(values[index] + values[cursor]) % 256])
        return encrypted

    def _digest_array(self, value: str) -> list[int]:
        return self._hex_bytes(self._md5(self._string_bytes(value)))

    def _url_digest(self, url: str) -> list[int]:
        first = self._md5([ord(char) for char in url])
        return self._hex_bytes(self._md5(self._hex_bytes(first)))

    def build(self, url: str) -> str:
        import base64

        encoded_ua = base64.b64encode(
            self._rc4(b"\x00\x01\x0c", self.user_agent.encode("iso-8859-1"))
        ).decode("iso-8859-1")
        ua_digest = self._digest_array(encoded_ua)
        empty_digest = self._digest_array("d41d8cd98f00b204e9800998ecf8427e")
        url_digest = self._url_digest(url)
        now = int(time.time())
        values = [
            64, 0, 1, 12, url_digest[14], url_digest[15], empty_digest[14],
            empty_digest[15], ua_digest[14], ua_digest[15], now >> 24 & 255,
            now >> 16 & 255, now >> 8 & 255, now & 255, 32, 0, 190, 144,
        ]
        checksum = 0
        for value in values:
            checksum ^= value
        values.append(checksum)
        odds = values[::2]
        evens = values[1::2]
        merged = odds + evens
        payload = bytes([
            merged[0], merged[10], merged[1], merged[11], merged[2], merged[12],
            merged[3], merged[13], merged[4], merged[14], merged[5], merged[15],
            merged[6], merged[16], merged[7], merged[17], merged[8], merged[18], merged[9],
        ])
        encrypted = bytes([2, 255]) + bytes(self._rc4(b"\xff", payload))
        result = ""
        for index in range(0, len(encrypted), 3):
            first, second, third = encrypted[index:index + 3]
            triplet = (first << 16) | (second << 8) | third
            result += (
                self._alphabet[(triplet & 16515072) >> 18]
                + self._alphabet[(triplet & 258048) >> 12]
                + self._alphabet[(triplet & 4032) >> 6]
                + self._alphabet[triplet & 63]
            )
        return f"{url}&X-Bogus={result}"


def _cookies_from_file(cookie_file: str | None) -> str:
    if not cookie_file:
        raise DiscoveryError("Cần cookies.txt Douyin để tìm kiếm hoặc xem hot search.")
    path = Path(cookie_file)
    if not path.is_file():
        raise DiscoveryError("Không tìm thấy cookies.txt đã lưu. Hãy cung cấp lại cookie Douyin.")
    jar = MozillaCookieJar(str(path))
    try:
        jar.load(ignore_discard=True, ignore_expires=True)
    except (OSError, ValueError) as error:
        raise DiscoveryError(f"Không đọc được cookies.txt: {error}") from error
    pairs = [f"{cookie.name}={cookie.value}" for cookie in jar if "douyin.com" in cookie.domain]
    if not pairs:
        raise DiscoveryError("cookies.txt không có cookie Douyin còn dùng được.")
    return "; ".join(pairs)


def _default_query(cookie_header: str) -> dict[str, Any]:
    ms_token = ""
    for pair in cookie_header.split("; "):
        if pair.startswith("msToken="):
            ms_token = pair.partition("=")[2]
            break
    return {
        "device_platform": "webapp", "aid": "6383", "channel": "channel_pc_web",
        "pc_client_type": "1", "cookie_enabled": "true", "browser_language": "zh-CN",
        "browser_platform": "Win32", "browser_name": "Chrome", "browser_version": "139.0.0.0",
        "browser_online": "true", "engine_name": "Blink", "os_name": "Windows",
        "platform": "PC", "msToken": ms_token,
    }


def _request_json(path: str, params: dict[str, Any], cookie_header: str,
                  stage_callback: Callable[[str], None] | None = None) -> dict[str, Any]:
    query = urlencode(params)
    signed_url = XBogusSigner().build(f"{BASE_URL}{path}?{query}")
    request = Request(signed_url, headers={
        "User-Agent": USER_AGENT, "Referer": "https://www.douyin.com/?recommend=1",
        "Accept": "application/json, text/plain, */*", "Accept-Language": "zh-CN,zh;q=0.9",
        "Cookie": cookie_header,
    })
    if stage_callback:
        stage_callback("Đang lấy dữ liệu công khai từ Douyin")
    try:
        with urlopen(request, timeout=30) as response:  # nosec B310 - fixed HTTPS host above
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        raise DiscoveryError(f"Douyin từ chối yêu cầu (HTTP {error.code}). Hãy thử cookie mới sau ít phút.") from error
    except URLError as error:
        raise DiscoveryError(f"Không thể kết nối Douyin: {error.reason}") from error
    except (TimeoutError, json.JSONDecodeError) as error:
        raise DiscoveryError("Douyin không trả dữ liệu hợp lệ. Hãy thử lại hoặc thay cookie mới.") from error
    if not isinstance(payload, dict):
        raise DiscoveryError("Douyin trả về dữ liệu không hợp lệ.")
    status = int(payload.get("status_code") or 0)
    if status:
        message = str(payload.get("status_msg") or "")
        if status == 2483 or "登录" in message:
            raise DiscoveryError("Phiên Douyin đã hết hạn; hãy thay cookies.txt mới.")
        raise DiscoveryError(f"Douyin chưa trả kết quả (mã {status}). {message}".strip())
    return payload


def _safe_name(value: str) -> str:
    return "".join(char if char.isalnum() else "_" for char in value).strip("_")[:40] or "query"


def _write_snapshot(root: Path, kind: str, items: list[DiscoveryItem], keyword: str = "") -> Path:
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{_safe_name(keyword)}_{stamp}.jsonl" if keyword else f"{stamp}.jsonl"
    path = root / kind / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(item.to_dict(), ensure_ascii=False) + "\n" for item in items), encoding="utf-8")
    return path


def append_download_manifest(output_root: Path, *, url: str, title: str, uploader: str,
                             media_path: Path) -> Path:
    """Append the media result in a compact, JSONL-compatible project manifest."""
    path = output_root / "download_manifest.jsonl"
    entry = {
        "saved_at": datetime.now().isoformat(timespec="seconds"),
        "source_url": url,
        "title": title,
        "uploader": uploader,
        "media_path": str(media_path),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return path


def fetch_hot_search(cookie_file: str | None, output_root: Path,
                     limit: int = 30, stage_callback: Callable[[str], None] | None = None) -> DiscoverySnapshot:
    cookies = _cookies_from_file(cookie_file)
    params = _default_query(cookies)
    params.update({"detail_list": "1", "source": "6"})
    raw = _request_json("/aweme/v1/web/hot/search/list/", params, cookies, stage_callback)
    data = raw.get("data") if isinstance(raw.get("data"), dict) else raw
    words = data.get("word_list", []) if isinstance(data, dict) else []
    items = [
        DiscoveryItem(
            kind="hot", title=str(word.get("word") or word.get("sentence") or ""),
            hot_value=str(word.get("hot_value") or word.get("hot_score") or ""),
        )
        for word in words if isinstance(word, dict) and (word.get("word") or word.get("sentence"))
    ][:max(1, limit)]
    path = _write_snapshot(output_root, "hot_board", items)
    return DiscoverySnapshot("hot_board", items, path)


def _format_time(value: Any) -> str:
    try:
        return datetime.fromtimestamp(int(value)).strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError, OSError):
        return ""


def search_videos(cookie_file: str | None, output_root: Path, keyword: str, *, limit: int = 30,
                  sort_type: int = 0, publish_time: int = 0,
                  stage_callback: Callable[[str], None] | None = None) -> DiscoverySnapshot:
    cleaned = keyword.strip()
    if not cleaned:
        raise DiscoveryError("Hãy nhập từ khóa cần tìm.")
    cookies = _cookies_from_file(cookie_file)
    params = _default_query(cookies)
    params.update({
        "keyword": cleaned, "search_channel": "aweme_video_web", "sort_type": sort_type,
        "publish_time": publish_time, "search_source": "normal_search", "query_correct_type": "1",
        "is_filter_search": 1 if (sort_type or publish_time) else 0, "offset": 0,
        "count": min(max(limit, 1), 50),
    })
    raw = _request_json("/aweme/v1/web/general/search/single/", params, cookies, stage_callback)
    entries = raw.get("data", []) if isinstance(raw.get("data"), list) else []
    items: list[DiscoveryItem] = []
    seen: set[str] = set()
    for entry in entries:
        source = entry.get("aweme_info") if isinstance(entry, dict) else None
        if not isinstance(source, dict):
            continue
        aweme_id = str(source.get("aweme_id") or "")
        if not aweme_id or aweme_id in seen:
            continue
        seen.add(aweme_id)
        author = source.get("author") if isinstance(source.get("author"), dict) else {}
        stats = source.get("statistics") if isinstance(source.get("statistics"), dict) else {}
        cover = source.get("cover") if isinstance(source.get("cover"), dict) else {}
        urls = cover.get("url_list") if isinstance(cover.get("url_list"), list) else []
        items.append(DiscoveryItem(
            kind="video", title=str(source.get("desc") or f"Video {aweme_id}"),
            author=str(author.get("nickname") or ""), likes=int(stats.get("digg_count") or 0),
            published_at=_format_time(source.get("create_time")),
            url=f"https://www.douyin.com/video/{aweme_id}", aweme_id=aweme_id,
            cover_url=str(urls[0]) if urls else "",
        ))
        if len(items) >= limit:
            break
    path = _write_snapshot(output_root, "search", items, cleaned)
    return DiscoverySnapshot("search", items, path, cleaned)
