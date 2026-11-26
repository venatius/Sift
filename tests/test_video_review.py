import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sift.image_analysis import AnalysisCancelled
from sift.video_review import HEIGHT, PREVIEW_FPS, PREVIEW_SECONDS, WIDTH, decode_preview


class VideoReviewTests(unittest.TestCase):
    def setUp(self):
        base = Path(__file__).resolve().parents[1] / "test_data_auto"
        base.mkdir(exist_ok=True)
        temporary = tempfile.TemporaryDirectory(dir=base)
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.file = self.root / "video.mp4"

    def row(self):
        info = self.file.stat()
        return {
            "path": str(self.file),
            "root": str(self.root),
            "size": info.st_size,
            "modified_ns": info.st_mtime_ns,
            "media_kind": "video",
        }

    def test_cancel_and_stale_source_stop_before_decode(self):
        self.file.write_bytes(b"synthetic bytes")
        row = self.row()
        self.file.write_bytes(b"different synthetic bytes")
        with patch("sift.video_review._decode") as decoder:
            with self.assertRaisesRegex(ValueError, "changed since the scan"):
                decode_preview(row, cancel=lambda: False)
            with self.assertRaises(AnalysisCancelled):
                decode_preview(row, cancel=lambda: True)
        decoder.assert_not_called()

    @unittest.skipUnless(shutil.which("ffmpeg"), "optional FFmpeg is not installed")
    def test_local_mp4_preview_is_bounded_and_seekable(self):
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=160x90:rate=12",
                "-t",
                "6",
                "-c:v",
                "mpeg4",
                str(self.file),
            ],
            check=True,
            timeout=15,
        )
        original = self.row()
        before = self.file.read_bytes()
        frames = decode_preview(original, cancel=lambda: False)
        self.assertEqual(len(frames), PREVIEW_FPS * PREVIEW_SECONDS)
        self.assertEqual((frames[0].width(), frames[0].height()), (WIDTH, HEIGHT))
        tail = decode_preview(original, cancel=lambda: False, start=5)
        self.assertEqual(len(tail), PREVIEW_FPS)
        self.assertEqual((self.file.read_bytes(), self.row()), (before, original))

    @unittest.skipUnless(shutil.which("ffmpeg"), "optional FFmpeg is not installed")
    def test_playlist_is_not_a_video_preview(self):
        self.file.write_text("#EXTM3U\n#EXTINF:5,\nmissing.ts\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Could not decode"):
            decode_preview(self.row(), cancel=lambda: False)
