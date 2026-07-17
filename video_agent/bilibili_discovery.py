"""Best-effort Bilibili public discovery snapshots.

The public web endpoints can change or apply regional/login restrictions.  This
adapter only reads listing metadata and hands a chosen public URL to yt-dlp; it
does not attempt to bypass access controls.
"""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import re
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .douyin_discovery import DiscoveryError, DiscoveryItem, DiscoverySnapshot, USER_AGENT


API_BASE = "https://api.bilibili.com"


def _request(path: str, params: dict[str, Any], stage_callback: Callable[[str], None] | None) -> dict[str, Any]:
    if stage_callback:
        stage_callback("Đang đọc danh sách công khai Bilibili")
    request = Request(
        f"{API_BASE}{path}?{urlencode(params)}",
        headers={"User-Agent": USER_AGENT, "Referer": "https://www.bilibili.com/"},
    )
    try:
        with urlopen(request, timeout=20) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        raise DiscoveryError(f"Bilibili từ chối yêu cầu (HTTP {error.code}). Hãy thử lại sau.") from error
    except (URLError, OSError, ValueError) as error:
        raise DiscoveryError(f"Không thể đọc dữ liệu Bilibili: {error}") from error
    if payload.get("code") != 0:
        raise DiscoveryError(f"Bilibili chưa trả kết quả ({payload.get('code')}): {payload.get('message', '')}".strip())
    return payload.get("data") or {}


def _clean(value: Any) -> str:
    return re.sub(r"<[^>]+>", "", str(value or "")).strip()


def _snapshot(root: Path, kind: str, keyword: str, items: list[DiscoveryItem]) -> DiscoverySnapshot:
    folder = root / kind
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_keyword = re.sub(r"[^\w.-]+", "_", keyword, flags=re.UNICODE).strip("_") or "popular"
    path = folder / f"bilibili_{safe_keyword}_{stamp}.jsonl"
    path.write_text("\n".join(json.dumps(item.to_dict(), ensure_ascii=False) for item in items) + ("\n" if items else ""), encoding="utf-8")
    return DiscoverySnapshot(kind, items, path, keyword)


def fetch_bilibili_popular(root: Path, limit: int = 30,
                           stage_callback: Callable[[str], None] | None = None) -> DiscoverySnapshot:
    data = _request("/x/web-interface/popular", {"pn": 1, "ps": min(max(limit, 1), 50)}, stage_callback)
    items = []
    for entry in data.get("list", [])[:limit]:
        stat = entry.get("stat") or {}
        items.append(DiscoveryItem(
            kind="video", title=_clean(entry.get("title")), author=_clean(entry.get("owner", {}).get("name")),
            likes=int(stat.get("like") or 0), published_at=str(entry.get("pubdate") or ""),
            url=f"https://www.bilibili.com/video/{entry.get('bvid')}" if entry.get("bvid") else "",
            cover_url=str(entry.get("pic") or ""), aweme_id=str(entry.get("bvid") or ""),
            hot_value=str(stat.get("view") or ""),
        ))
    return _snapshot(root, "hot_board", "popular", items)


def search_bilibili_videos(root: Path, keyword: str, limit: int = 30,
                           stage_callback: Callable[[str], None] | None = None) -> DiscoverySnapshot:
    cleaned = keyword.strip()
    if not cleaned:
        raise DiscoveryError("Hãy nhập từ khóa cần tìm.")
    params = {"search_type": "video", "keyword": cleaned, "page": 1, "page_size": min(max(limit, 1), 50)}
    try:
        data = _request("/x/web-interface/wbi/search/type", params, stage_callback)
    except DiscoveryError:
        # Older public deployments expose the equivalent non-WBI endpoint.
        data = _request("/x/web-interface/search/type", params, stage_callback)
    entries = data.get("result") or data.get("data", {}).get("result") or []
    items = []
    for entry in entries[:limit]:
        bvid = str(entry.get("bvid") or "")
        items.append(DiscoveryItem(
            kind="video", title=_clean(entry.get("title")), author=_clean(entry.get("author")),
            likes=int(entry.get("like") or 0), published_at=str(entry.get("pubdate") or ""),
            url=str(entry.get("arcurl") or (f"https://www.bilibili.com/video/{bvid}" if bvid else "")),
            cover_url=str(entry.get("pic") or ""), aweme_id=bvid, hot_value=str(entry.get("play") or ""),
        ))
    return _snapshot(root, "search", cleaned, items)
