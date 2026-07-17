import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from video_agent.bilibili_discovery import fetch_bilibili_popular, search_bilibili_videos


class BilibiliDiscoveryTests(unittest.TestCase):
    def test_popular_snapshot_is_portable_jsonl(self):
        response = {"list": [{"title": "Video", "bvid": "BV1xx", "owner": {"name": "Tác giả"}, "stat": {"like": 12, "view": 34}}]}
        with tempfile.TemporaryDirectory() as directory, patch("video_agent.bilibili_discovery._request", return_value=response):
            snapshot = fetch_bilibili_popular(Path(directory), 10)
            self.assertEqual(snapshot.items[0].url, "https://www.bilibili.com/video/BV1xx")
            self.assertTrue(snapshot.path.is_file())

    def test_search_uses_public_video_url(self):
        response = {"result": [{"title": "<em>mèo</em>", "author": "A", "bvid": "BV2yy", "play": 7}]}
        with tempfile.TemporaryDirectory() as directory, patch("video_agent.bilibili_discovery._request", return_value=response):
            snapshot = search_bilibili_videos(Path(directory), "mèo", 10)
            self.assertEqual(snapshot.items[0].title, "mèo")
            self.assertEqual(snapshot.items[0].url, "https://www.bilibili.com/video/BV2yy")


if __name__ == "__main__":
    unittest.main()
