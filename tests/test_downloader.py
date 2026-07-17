import unittest

from video_agent.downloader import (
    DownloaderError, _QuietLogger, _friendly_error, detect_source_platform,
    export_douyin_cookies, validate_source_url,
)


class DownloaderTests(unittest.TestCase):
    def test_accepts_supported_public_hosts(self):
        self.assertEqual(validate_source_url("https://www.bilibili.com/video/BV123"), "https://www.bilibili.com/video/BV123")
        self.assertEqual(validate_source_url("https://v.douyin.com/example/"), "https://v.douyin.com/example/")

    def test_normalizes_douyin_jingxuan_modal_url(self):
        actual = validate_source_url("https://www.douyin.com/jingxuan?modal_id=7663064561997679926")
        self.assertEqual(actual, "https://www.douyin.com/video/7663064561997679926")

    def test_detects_platform_for_supported_urls(self):
        self.assertEqual(detect_source_platform("https://www.douyin.com/video/123"), "douyin")
        self.assertEqual(detect_source_platform("https://www.bilibili.com/video/BV1xx"), "bilibili")
        self.assertEqual(detect_source_platform("https://b23.tv/abc"), "bilibili")

    def test_rejects_unrelated_or_unsafe_urls(self):
        for url in ("file:///tmp/video.mp4", "https://example.com/video", "javascript:alert(1)"):
            with self.assertRaises(DownloaderError):
                validate_source_url(url)

    def test_cookie_database_error_is_actionable(self):
        message = _friendly_error('could not find chrome cookies database in "User Data"')
        self.assertIn("Không tìm thấy", message)
        self.assertIn("cookies.txt", message)

    def test_locked_cookie_database_error_is_actionable(self):
        message = _friendly_error("Could not copy Chrome cookie database. See issue 7271")
        self.assertIn("đang khóa", message)
        self.assertIn("đóng", message.lower())

    def test_dpapi_cookie_error_recommends_supported_fallback(self):
        message = _friendly_error("Failed to decrypt with DPAPI. See issue 10927")
        self.assertIn("DPAPI", message)
        self.assertIn("Firefox", message)
        self.assertIn("cookies.txt", message)

    def test_cookie_export_rejects_unknown_browser(self):
        from pathlib import Path
        with self.assertRaises(DownloaderError):
            export_douyin_cookies("unknown", Path("cookies.txt"))

    def test_quiet_logger_supports_yt_dlp_cookie_interface(self):
        logger = _QuietLogger()
        for method in ("debug", "info", "warning", "error"):
            self.assertTrue(callable(getattr(logger, method)))
            getattr(logger, method)("message")


if __name__ == "__main__":
    unittest.main()
