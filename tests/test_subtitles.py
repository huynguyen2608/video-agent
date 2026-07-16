import unittest

from video_agent.models import SubtitleCue
from video_agent.subtitles import parse_srt, serialize_srt, validate_cues


SAMPLE = """1
00:00:01,000 --> 00:00:03,200
Xin chào

2
00:00:04,000 --> 00:00:06,500
Dòng một
Dòng hai
"""


class SubtitleTests(unittest.TestCase):
    def test_parse_and_serialize_round_trip(self):
        cues = parse_srt(SAMPLE)
        self.assertEqual(len(cues), 2)
        self.assertEqual(cues[1].text, "Dòng một\nDòng hai")
        restored = parse_srt(serialize_srt(cues))
        self.assertEqual(restored, cues)

    def test_validation_finds_overlap_and_out_of_range(self):
        cues = [SubtitleCue(0, 1000, "A"), SubtitleCue(900, 2200, "B")]
        issues = validate_cues(cues, media_duration_ms=2000)
        self.assertTrue(any("chồng thời gian" in issue for issue in issues))
        self.assertTrue(any("vượt quá" in issue for issue in issues))


if __name__ == "__main__":
    unittest.main()
