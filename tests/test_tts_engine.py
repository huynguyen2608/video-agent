import unittest

from video_agent.tts_engine import list_sapi_voices, vietnamese_piper_model


class TtsEngineTests(unittest.TestCase):
    def test_windows_has_at_least_one_sapi_voice(self):
        voices = list_sapi_voices()
        self.assertTrue(voices)
        self.assertTrue(all(voice.name for voice in voices))

    def test_vietnamese_piper_model_is_installed(self):
        model = vietnamese_piper_model()
        self.assertIsNotNone(model)
        self.assertTrue(model.is_file())


if __name__ == "__main__":
    unittest.main()
