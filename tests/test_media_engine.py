from pathlib import Path
import unittest

from video_agent.media_engine import find_ffmpeg, inspect_capabilities


class MediaEngineTests(unittest.TestCase):
    def test_bundled_ffmpeg_is_available(self):
        executable = Path(find_ffmpeg())
        self.assertTrue(executable.is_file())

    def test_ffmpeg_supports_h264_and_required_filters(self):
        capabilities = inspect_capabilities()
        self.assertTrue(capabilities.has_h264)
        self.assertIn("scale", capabilities.filters)


if __name__ == "__main__":
    unittest.main()
