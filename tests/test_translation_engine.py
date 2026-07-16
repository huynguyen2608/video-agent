import tempfile
from pathlib import Path
import unittest

from video_agent.translation_engine import load_memory, save_memory


class TranslationMemoryTests(unittest.TestCase):
    def test_translation_memory_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "memory.json"
            save_memory(path, {"hash": "Xin chào"})
            self.assertEqual(load_memory(path), {"hash": "Xin chào"})


if __name__ == "__main__":
    unittest.main()
