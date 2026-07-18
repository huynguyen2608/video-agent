import unittest

from video_agent.models import SubtitleCue
from video_agent.translation_engine import _cached_translation, _key, _translation_units


class TranslationAlignmentTests(unittest.TestCase):
    def test_translation_units_keep_one_index_for_every_cue(self):
        cues = [
            SubtitleCue(0, 500, "你"),
            SubtitleCue(550, 1200, "好吗"),
            SubtitleCue(1300, 2000, "我们走吧"),
        ]
        units = _translation_units(cues)
        self.assertEqual([indexes for indexes, _text in units], [[0], [1], [2]])

    def test_empty_memory_entry_is_not_a_translation_cache_hit(self):
        key = _key("你好", "Tiếng Việt", "Offline")
        self.assertEqual(_cached_translation({key: ""}, "你好", "Tiếng Việt", "Offline"), "")
        self.assertEqual(_cached_translation({key: "Xin chào"}, "你好", "Tiếng Việt", "Offline"), "Xin chào")


if __name__ == "__main__":
    unittest.main()
