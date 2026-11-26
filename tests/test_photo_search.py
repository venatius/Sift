import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from sift import photo_search


class PhotoSearchTests(unittest.TestCase):
    def test_paged_search_ranks_and_deduplicates_saved_paths(self):
        pages = [
            ([{"id": 1, "path": "same", "thumbnail": b"low"}], True),
            (
                [
                    {"id": 2, "path": "other", "thumbnail": b"mid"},
                    {"id": 3, "path": "same", "thumbnail": b"high"},
                ],
                False,
            ),
        ]
        with (
            closing(sqlite3.connect(":memory:")) as conn,
            patch.object(photo_search.image_store, "browse", side_effect=pages) as browse,
            patch.object(photo_search, "LocalRecognizer") as recognizer,
        ):
            model = recognizer.return_value
            model.description_score.side_effect = [0.1, 0.3, 0.7]
            rows = photo_search.search(conn, "receipt", Path("unused"), root_id=4)
            self.assertEqual([row["id"] for row in rows], [3, 2])
            self.assertEqual([call.kwargs["after"] for call in browse.call_args_list], [0, 1])
            self.assertTrue(all(call.kwargs["root_id"] == 4 for call in browse.call_args_list))
            model.encode_description.assert_called_once_with("receipt")
            self.assertFalse(conn.in_transaction)
