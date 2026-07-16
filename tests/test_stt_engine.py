import tempfile
from pathlib import Path
import unittest

from video_agent.models import SubtitleCue
from video_agent.stt_engine import load_transcript_cache, save_transcript_cache


class SttCacheTests(unittest.TestCase):
    def test_transcript_cache_round_trip(self):
        cues = [SubtitleCue(100, 1200, "Xin chào", "stt")]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "transcript.json"
            save_transcript_cache(path, cues, "vi", 0.98)
            restored, language, probability = load_transcript_cache(path)
        self.assertEqual(restored, cues)
        self.assertEqual(language, "vi")
        self.assertAlmostEqual(probability, 0.98)


if __name__ == "__main__":
    unittest.main()
