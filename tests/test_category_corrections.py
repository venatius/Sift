import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from sift import database, image_store, image_worker
from sift.worker import ScanWorker


class CategoryCorrectionTests(unittest.TestCase):
    def test_correction_survives_recognition_and_applies_only_to_current_content(self):
        base = Path(__file__).resolve().parents[1] / "test_data_auto"
        directory = Path(self.enterContext(tempfile.TemporaryDirectory(dir=base)))
        root = directory / "fixtures"
        root.mkdir()
        source = root / "sample.png"
        Image.new("RGB", (32, 32), "red").save(source)
        original = source.read_bytes(), source.stat().st_mtime_ns
        db = str(directory / "library.db")
        with closing(database.connect(db)) as conn:
            database.init_db(conn)
        ScanWorker(str(root), db).run()
        image_worker.prepare(db)

        def browse(category="all"):
            with closing(database.connect_readonly(db)) as conn:
                return image_store.browse(conn, category=category)[0]

        saved = browse()[0]
        file_id, digest = saved["id"], saved["input_sha256"]
        with self.assertRaisesRegex(ValueError, "changed"):
            image_store.set_category(db, file_id, "Screenshots", expected_sha256="old")
        self.assertEqual(len(list(directory.glob("*.bak"))), 1)
        for category in ("Documents", "Screenshots"):
            image_store.set_category(db, file_id, category, expected_sha256=digest)
        self.assertEqual(len(list(directory.glob("*.bak"))), 2)

        with patch.object(image_worker, "LocalRecognizer") as model:
            model.return_value.return_value = ("Everyday photos", "pet-photo.png", 1)
            image_worker.recognize(db, None, lambda: False, lambda _: None)
        row = browse("Screenshots")[0]
        self.assertEqual(
            (row["category"], row["category_manual"], row["uncertain"]), ("Screenshots", 1, 0)
        )
        self.assertIsNone(row["suggested"])
        self.assertEqual(browse("Everyday photos"), [])
        self.assertEqual((source.read_bytes(), source.stat().st_mtime_ns), original)

        image_store.set_category(db, file_id, None, expected_sha256=digest)
        automatic = browse("Everyday photos")[0]
        self.assertEqual(
            (automatic["category_manual"], automatic["suggested"]), (0, "pet-photo.png")
        )
        image_store.set_category(db, file_id, "Screenshots", expected_sha256=digest)
        Image.new("RGB", (48, 48), "blue").save(source)
        ScanWorker(str(root), db).run()
        image_worker.prepare(db)
        self.assertEqual(browse("Screenshots"), [])
        self.assertEqual(browse()[0]["category_manual"], 0)
        with self.assertRaisesRegex(ValueError, "changed"):
            image_store.set_category(db, file_id, None, expected_sha256=digest)
