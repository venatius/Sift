"""Local description ranking over current saved photo previews; no persistent index."""

import math
import sqlite3

from . import image_store
from .image_analysis import checkpoint
from .local_recognition import LocalRecognizer

MAX_RESULTS = 20
MAX_QUERY_LENGTH = 256


def search(conn, query, model_dir, *, root_id=None, cancel=lambda: False):
    """Return up to twenty browse-compatible rows, best first, with a cosine score.

    Every eligible saved image is compared. Queries and embeddings are never saved;
    originals are never opened. Scores are estimates, including for poor matches.
    Cancellation is checked between queries, model loading and individual inferences.
    The caller must supply an idle connection; a read-only connection is preferred.
    """
    if not isinstance(query, str) or not query.strip():
        raise ValueError("Enter a description to search prepared photos")
    query = query.strip()
    if len(query) > MAX_QUERY_LENGTH:
        raise ValueError("Use a description of at most 256 characters")
    checkpoint(cancel)
    if conn.in_transaction:
        raise ValueError("Photo search requires a connection without an active transaction")
    results = []
    model = None
    description_features = None
    after = 0
    failed = 0
    conn.set_progress_handler(lambda: int(cancel()), 1000)
    conn.execute("BEGIN")
    try:
        while True:
            checkpoint(cancel)
            rows, more = image_store.browse(
                conn, root_id=root_id, status="ready", kind="image", after=after
            )
            for row in rows:
                checkpoint(cancel)
                if model is None:
                    model = LocalRecognizer(model_dir)
                    checkpoint(cancel)
                    description_features = model.encode_description(query)
                    checkpoint(cancel)
                try:
                    score = float(model.description_score(row["thumbnail"], description_features))
                    if not math.isfinite(score):
                        raise ValueError("Non-finite image score")
                except (OSError, ValueError):
                    failed += 1
                    continue
                checkpoint(cancel)
                row["score"] = score
                previous = next((item for item in results if item["path"] == row["path"]), None)
                if previous is not None:
                    if (-previous["score"], previous["id"]) <= (-score, row["id"]):
                        continue
                    results.remove(previous)
                results.append(row)
                results.sort(key=lambda item: (-item["score"], item["id"]))
                if len(results) > MAX_RESULTS:
                    results.pop()
            if not more:
                break
            after = rows[-1]["id"]
        checkpoint(cancel)
        if failed and not results:
            raise ValueError("Prepared photos could not be scored; rebuild previews and try again")
        for row in results:
            row["search_failed"] = failed
        return results
    except sqlite3.OperationalError:
        checkpoint(cancel)
        raise
    finally:
        conn.set_progress_handler(None, 0)
        conn.rollback()
