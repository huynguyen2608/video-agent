import unittest

from video_agent.models import SubtitleCue
from video_agent.subtitle_render import build_ass


class SubtitleRenderTests(unittest.TestCase):
    def test_build_ass_preserves_timing_and_escapes_text(self):
        result = build_ass([SubtitleCue(1000, 2500, "Xin {chào}\nViệt Nam")], 1920, 1080, "Trắng viền đen", "Dưới")
        self.assertIn("0:00:01.00,0:00:02.50", result)
        self.assertIn(r"Xin \{chào\}\NViệt Nam", result)
        self.assertIn("Alignment", result)


if __name__ == "__main__":
    unittest.main()
