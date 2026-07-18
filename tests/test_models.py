import tempfile
from pathlib import Path
import unittest

from video_agent.models import JobRecord, MediaAsset, Project, QueueItem, SubtitleCue


class ProjectPersistenceTests(unittest.TestCase):
    def test_media_asset_has_display_name_for_local_and_url_sources(self):
        self.assertEqual(MediaAsset(path=r"C:\Video\sample.mp4").display_name, "sample.mp4")
        self.assertEqual(MediaAsset(source_url="https://example.com/video").display_name, "https://example.com/video")

    def test_project_round_trip_preserves_local_asset_and_settings(self):
        project = Project(name="Video mẫu", rights_confirmed=True)
        project.asset = MediaAsset(path=r"C:\Video\mẫu.mp4", size_bytes=12345, suffix=".mp4")
        project.settings.target_language = "Tiếng Anh"
        project.settings.performance_profile = "weak"
        project.settings.stt_segment_seconds = 600
        project.settings.replacement_audio_path = r"C:\Audio\background.mp3"
        project.settings.replacement_audio_fit = "Lặp nhạc"
        project.settings.edit_aspect_ratio = "9:16"
        project.settings.export_preset = "TikTok / Reels · 9:16"
        project.settings.rights_note = "Được chủ sở hữu cho phép biên tập"
        project.subtitle_cues = [SubtitleCue(1000, 2500, "Xin chào")]
        project.jobs = [JobRecord(kind="proxy", label="Tạo proxy", status="completed", progress=100)]
        project.queue_items = [QueueItem(url="https://www.bilibili.com/video/BV1xx", platform="bilibili", status="pending")]

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.videoagent.json"
            project.save(path)
            restored = Project.load(path)

        self.assertEqual(restored.name, "Video mẫu")
        self.assertTrue(restored.rights_confirmed)
        self.assertEqual(restored.asset.path, r"C:\Video\mẫu.mp4")
        self.assertEqual(restored.settings.target_language, "Tiếng Anh")
        self.assertEqual(restored.settings.performance_profile, "weak")
        self.assertEqual(restored.settings.stt_segment_seconds, 600)
        self.assertEqual(restored.settings.replacement_audio_path, r"C:\Audio\background.mp3")
        self.assertEqual(restored.settings.replacement_audio_fit, "Lặp nhạc")
        self.assertEqual(restored.settings.edit_aspect_ratio, "9:16")
        self.assertEqual(restored.settings.export_preset, "TikTok / Reels · 9:16")
        self.assertEqual(restored.settings.rights_note, "Được chủ sở hữu cho phép biên tập")
        self.assertEqual(restored.subtitle_cues[0].text, "Xin chào")
        self.assertEqual(restored.jobs[0].status, "completed")
        self.assertEqual(restored.queue_items[0].platform, "bilibili")



if __name__ == "__main__":
    unittest.main()
