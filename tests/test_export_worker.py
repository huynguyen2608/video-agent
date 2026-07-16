from pathlib import Path
import subprocess
import tempfile
import unittest

from video_agent.app import ExportWorker
from video_agent.media_engine import find_ffmpeg, probe_media
from video_agent.models import SubtitleCue


class ExportWorkerTests(unittest.TestCase):
    def test_export_worker_creates_full_short_and_content(self):
        executable = find_ffmpeg()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "source.mp4"
            made = subprocess.run([
                executable, "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=24",
                "-f", "lavfi", "-i", "sine=frequency=440", "-t", "2",
                "-c:v", "libx264", "-c:a", "aac", str(source),
            ], capture_output=True, text=True, check=False)
            self.assertEqual(made.returncode, 0, made.stderr)
            output = root / "exports"
            worker = ExportWorker(
                source, output, [SubtitleCue(0, 1000, "Xin chào")], (320, 180), "Video thử nghiệm",
                {
                    "aspect_ratio": "Giữ nguyên", "speed": "1.0×", "frame": "Không", "color": "Gốc",
                    "subtitle_style": "Trắng viền đen", "subtitle_position": "Dưới",
                    "old_subtitle_mode": "Không che phụ đề cũ", "audio_mode": "Giữ âm thanh gốc",
                    "short_aspect_ratio": "9:16", "short_duration_seconds": 50,
                },
                {"full": True, "short": True, "content": True}, 2000,
            )
            worker.run()
            self.assertTrue((output / "full-video.mp4").is_file())
            self.assertTrue((output / "short-video.mp4").is_file())
            self.assertTrue((output / "publish-content.md").is_file())
            self.assertEqual((probe_media(output / "short-video.mp4").width, probe_media(output / "short-video.mp4").height), (720, 1280))
            self.assertIn("Video thử nghiệm", (output / "publish-content.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
