import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from sift import database, image_store, image_worker
from sift.metadata import MetadataResult
from sift.worker import ScanWorker


class ReviewStoreTests(unittest.TestCase):
    def setUp(self):
        base = Path(__file__).resolve().parents[1] / "test_data_auto"
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory(dir=base)))
        self.library = self.directory / "library"
        self.library.mkdir()
        self.db_path = str(self.directory / "test.db")
        with closing(database.connect(self.db_path)) as conn:
            database.init_db(conn)

    def test_worker_reuses_labels_without_loading_the_model(self):
        Image.new("RGB", (32, 32), "red").save(self.library / "sample.png")
        ScanWorker(str(self.library), self.db_path).run()
        image_worker.prepare(self.db_path)

        def categorize():
            worker = image_worker.ImageWorker(self.db_path, "recognize", root_id=None)
            results = []
            errors = []
            worker.result_ready.connect(results.append)
            worker.failed.connect(errors.append)
            worker.run()
            self.assertEqual(errors, [])
            return results[0]

        with patch.object(image_worker, "LocalRecognizer") as model_factory:
            model_factory.return_value.return_value = ("Screenshots", "screenshot.png", 0)
            self.assertEqual(categorize(), {"classified": 1, "failed": 0, "reused": 0})
            self.assertEqual(categorize(), {"classified": 0, "failed": 0, "reused": 1})
            model_factory.assert_called_once()
            model_factory.return_value.assert_called_once()
            with patch.object(image_store, "RECOGNITION_VERSION", "new-version"):
                self.assertEqual(categorize(), {"classified": 1, "failed": 0, "reused": 0})
            self.assertEqual(model_factory.call_count, 2)

    def test_media_kind_filters_require_current_successful_metadata(self):
        with closing(database.connect(self.db_path)) as conn:
            root = conn.execute(
                "INSERT INTO roots (path, added_at) VALUES (?, 0)", (str(self.library),)
            ).lastrowid
            for kind in ("video", "audio", "image", "stale"):
                file_id = conn.execute(
                    """INSERT INTO files (root_id,path,size,modified_ns,status,last_seen)
                    VALUES (?,?,20,100,'ok',0)""",
                    (root, str(self.library / kind)),
                ).lastrowid
                database.save_metadata(
                    conn,
                    file_id,
                    "test",
                    "1",
                    MetadataResult(
                        "ok",
                        media_kind="video" if kind == "stale" else kind,
                        width=1920,
                        height=1080,
                        duration_seconds=2.5,
                        capture_date="2025-01-01",
                    ),
                    20,
                    0.0,
                    90 if kind == "stale" else 100,
                )
            conn.commit()

        with closing(database.connect_readonly(self.db_path)) as conn:
            rows, more = image_store.browse(conn, kind="video")
            self.assertFalse(more)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["media_kind"], "video")
            self.assertEqual((rows[0]["media_width"], rows[0]["media_height"]), (1920, 1080))
            self.assertEqual(rows[0]["duration_seconds"], 2.5)
            self.assertEqual(rows[0]["capture_date"], "2025-01-01")
            for kind in ("audio", "image", "other"):
                rows, _ = image_store.browse(conn, kind=kind)
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0]["media_kind"], kind)
            self.assertIsNone(rows[0]["duration_seconds"])
