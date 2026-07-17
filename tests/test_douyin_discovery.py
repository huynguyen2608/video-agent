from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from video_agent.douyin_discovery import (
    XBogusSigner, append_download_manifest, fetch_hot_search, search_videos,
)


class DouyinDiscoveryTests(unittest.TestCase):
    def _cookie_file(self, root: Path) -> Path:
        path = root / "cookies.txt"
        path.write_text(
            "# Netscape HTTP Cookie File\n.douyin.com\tTRUE\t/\tFALSE\t2147483647\tmsToken\tdemo-token\n",
            encoding="utf-8",
        )
        return path

    def test_signer_adds_signature(self):
        signed = XBogusSigner().build("https://www.douyin.com/path?a=1")
        self.assertTrue(signed.startswith("https://www.douyin.com/path?a=1&X-Bogus="))
        self.assertGreater(len(signed.rsplit("=", 1)[-1]), 10)

    def test_hot_snapshot_is_written_as_jsonl(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with patch("video_agent.douyin_discovery._request_json", return_value={
                "data": {"word_list": [{"word": "mèo", "hot_value": 1000}, {"word": "phim"}]}
            }):
                snapshot = fetch_hot_search(str(self._cookie_file(root)), root, limit=1)
            self.assertEqual(snapshot.kind, "hot_board")
            self.assertEqual([item.title for item in snapshot.items], ["mèo"])
            self.assertTrue(snapshot.path.is_file())
            self.assertEqual(json.loads(snapshot.path.read_text(encoding="utf-8").strip())["kind"], "hot")

    def test_search_normalizes_video_result(self):
        payload = {
            "data": [{"aweme_info": {
                "aweme_id": "123", "desc": "Video thử", "create_time": 1_700_000_000,
                "author": {"nickname": "Tác giả"}, "statistics": {"digg_count": 42},
                "cover": {"url_list": ["https://cover.invalid/1.jpg"]},
            }}]
        }
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with patch("video_agent.douyin_discovery._request_json", return_value=payload):
                snapshot = search_videos(str(self._cookie_file(root)), root, "thử", limit=20)
            self.assertEqual(len(snapshot.items), 1)
            item = snapshot.items[0]
            self.assertEqual(item.author, "Tác giả")
            self.assertEqual(item.url, "https://www.douyin.com/video/123")
            self.assertIn("search", str(snapshot.path))

    def test_download_manifest_appends_entries(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = append_download_manifest(
                root, url="https://www.douyin.com/video/123", title="Video", uploader="Author",
                media_path=root / "source.mp4",
            )
            entry = json.loads(path.read_text(encoding="utf-8").strip())
            self.assertEqual(entry["title"], "Video")
            self.assertEqual(entry["uploader"], "Author")


if __name__ == "__main__":
    unittest.main()
