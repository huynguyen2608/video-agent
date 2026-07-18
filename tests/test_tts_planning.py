import unittest

from video_agent.models import SubtitleCue
from video_agent.tts_engine import plan_speech_cues


class TtsPlanningTests(unittest.TestCase):
    def test_natural_voice_groups_neighbouring_cues_without_changing_order(self):
        cues = [
            SubtitleCue(0, 900, "Xin chào"),
            SubtitleCue(980, 1900, "mọi người"),
            SubtitleCue(5000, 6000, "Câu mới"),
        ]
        groups = plan_speech_cues(cues, "natural")
        self.assertEqual(len(groups), 2)
        self.assertEqual((groups[0].start_ms, groups[0].end_ms), (0, 1900))
        self.assertEqual(groups[0].text, "Xin chào mọi người")
        self.assertEqual((groups[1].start_ms, groups[1].end_ms), (5000, 6000))

    def test_compact_voice_keeps_distant_cues_separate(self):
        cues = [SubtitleCue(0, 900, "Một"), SubtitleCue(1500, 2200, "Hai")]
        self.assertEqual(len(plan_speech_cues(cues, "compact")), 2)


if __name__ == "__main__":
    unittest.main()
