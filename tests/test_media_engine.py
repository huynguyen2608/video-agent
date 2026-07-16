from pathlib import Path
import subprocess
import tempfile
import unittest

from video_agent.media_engine import estimate_h264_size_bytes, find_ffmpeg, inspect_capabilities, probe_media, render_edited_video, split_audio_segments


class MediaEngineTests(unittest.TestCase):
    def test_bundled_ffmpeg_is_available(self):
        executable = Path(find_ffmpeg())
        self.assertTrue(executable.is_file())

    def test_ffmpeg_supports_h264_and_required_filters(self):
        capabilities = inspect_capabilities()
        self.assertTrue(capabilities.has_h264)
        self.assertIn("scale", capabilities.filters)

    def test_render_edited_video_creates_playable_short(self):
        executable = find_ffmpeg()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source, output = root / "source.mp4", root / "short.mp4"
            created = subprocess.run([
                executable, "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=24",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100",
                "-t", "1", "-c:v", "libx264", "-c:a", "aac", str(source),
            ], capture_output=True, text=True, check=False)
            self.assertEqual(created.returncode, 0, created.stderr)
            render_edited_video(
                source, output, aspect_ratio="1:1", speed="1.25×", frame="Khung tối",
                color="Sáng", old_subtitle_mode="Làm mờ", max_duration_seconds=1, duration_ms=1000,
            )
            info = probe_media(output)
            self.assertTrue(output.is_file())
            self.assertEqual((info.width, info.height), (1128, 1128))
            self.assertEqual(info.audio_streams, 1)

    def test_h264_export_estimate_scales_with_duration(self):
        short = estimate_h264_size_bytes(60_000, 1280, 720)
        long = estimate_h264_size_bytes(120_000, 1280, 720)
        self.assertGreater(short, 0)
        self.assertGreater(long, short)

    def test_split_audio_segments_creates_timestamp_reset_parts(self):
        executable = find_ffmpeg()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "source.wav"
            created = subprocess.run([
                executable, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi",
                "-i", "sine=frequency=440:sample_rate=16000", "-t", "2.1", str(source),
            ], capture_output=True, text=True, check=False)
            self.assertEqual(created.returncode, 0, created.stderr)
            parts = split_audio_segments(source, root / "parts", segment_seconds=1, duration_ms=2100)
            self.assertGreaterEqual(len(parts), 2)
            self.assertTrue(all(part.is_file() for part in parts))

    def test_render_edited_video_can_remove_audio(self):
        executable = find_ffmpeg()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source, output = root / "source.mp4", root / "mute.mp4"
            created = subprocess.run([
                executable, "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "testsrc2=size=160x90:rate=24",
                "-f", "lavfi", "-i", "sine=frequency=440", "-t", "1",
                "-c:v", "libx264", "-c:a", "aac", str(source),
            ], capture_output=True, text=True, check=False)
            self.assertEqual(created.returncode, 0, created.stderr)
            render_edited_video(source, output, audio_mode="Xóa âm thanh", duration_ms=1000)
            self.assertEqual(probe_media(output).audio_streams, 0)


if __name__ == "__main__":
    unittest.main()
