import tempfile
from pathlib import Path
import unittest

from video_agent.models import JobRecord, MediaAsset, Project, SubtitleCue


class ProjectPersistenceTests(unittest.TestCase):
    def test_media_asset_has_display_name_for_local_and_url_sources(self):
        self.assertEqual(MediaAsset(path=r"C:\Video\sample.mp4").display_name, "sample.mp4")
        self.assertEqual(MediaAsset(source_url="https://example.com/video").display_name, "https://example.com/video")

    def test_project_round_trip_preserves_local_asset_and_settings(self):
        project = Project(name="Video mẫu", rights_confirmed=True)
        project.asset = MediaAsset(path=r"C:\Video\mẫu.mp4", size_bytes=12345, suffix=".mp4")
        project.settings.target_language = "Tiếng Anh"
        project.subtitle_cues = [SubtitleCue(1000, 2500, "Xin chào")]
        project.jobs = [JobRecord(kind="proxy", label="Tạo proxy", status="completed", progress=100)]

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.videoagent.json"
            project.save(path)
            restored = Project.load(path)

        self.assertEqual(restored.name, "Video mẫu")
        self.assertTrue(restored.rights_confirmed)
        self.assertEqual(restored.asset.path, r"C:\Video\mẫu.mp4")
        self.assertEqual(restored.settings.target_language, "Tiếng Anh")
        self.assertEqual(restored.subtitle_cues[0].text, "Xin chào")
        self.assertEqual(restored.jobs[0].status, "completed")



if __name__ == "__main__":
    unittest.main()
