"""Decode a short silent preview from a validated local video handle."""

import math
import os
import shutil
import subprocess
import time

from PySide6.QtGui import QImage

from .image_analysis import checkpoint, source_signature
from .local_paths import is_network_path

PREVIEW_FPS = 12
PREVIEW_SECONDS = 5
WIDTH = 320
HEIGHT = 180
FRAME_BYTES = WIDTH * HEIGHT * 3
DECODE_TIMEOUT = 15


def decode_preview(row, *, cancel, start=0):
    """Return at most five seconds of frames without handing FFmpeg a user path."""
    checkpoint(cancel)
    if row.get("media_kind") != "video" or not math.isfinite(start) or start < 0:
        raise ValueError("Select a saved video to preview.")
    if is_network_path(row["path"]) or is_network_path(row["root"]):
        raise ValueError("Video previews require a local drive.")
    path, root = row["path"], row["root"]
    before = source_signature(path, root)
    if before[:2] != (row["size"], row["modified_ns"]):
        raise ValueError("The video changed since the scan. Scan the folder again.")
    exe = shutil.which("ffmpeg")
    if not exe:
        raise ValueError("FFmpeg is required for video previews.")

    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags), "rb") as source:
        opened = os.fstat(source.fileno())
        identity = (opened.st_size, opened.st_mtime_ns, opened.st_dev, opened.st_ino)
        if identity != before or source_signature(path, root) != before:
            raise ValueError("The video changed before decoding. Scan the folder again.")
        data = _decode(exe, source, start, cancel)
        if source_signature(path, root) != before:
            raise ValueError("The video changed during decoding. Scan the folder again.")
    checkpoint(cancel)
    return tuple(
        QImage(
            data[offset : offset + FRAME_BYTES],
            WIDTH,
            HEIGHT,
            WIDTH * 3,
            QImage.Format.Format_RGB888,
        ).copy()
        for offset in range(0, len(data), FRAME_BYTES)
    )


def _decode(exe, source, start, cancel):
    # fd uses the already-opened, seekable stdin. No file or network protocol,
    # playlist demuxer, remote track, or audio path is enabled for the input.
    filters = (
        f"fps={PREVIEW_FPS},scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,"
        f"pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2,setsar=1"
    )
    command = [
        exe,
        "-v",
        "error",
        "-nostdin",
        "-threads",
        "2",
        "-filter_threads",
        "1",
        "-max_alloc",
        "134217728",
        "-max_pixels",
        "24000000",
        "-protocol_whitelist",
        "fd",
        "-format_whitelist",
        "mov,matroska,avi,mpegts",
        "-ss",
        str(start),
        "-i",
        "fd:",
        "-map",
        "0:V:0",
        "-an",
        "-sn",
        "-dn",
        "-frames:v",
        str(PREVIEW_FPS * PREVIEW_SECONDS),
        "-t",
        str(PREVIEW_SECONDS),
        "-vf",
        filters,
        "-pix_fmt",
        "rgb24",
        "-c:v",
        "rawvideo",
        "-f",
        "rawvideo",
        "pipe:1",
    ]
    deadline = time.monotonic() + DECODE_TIMEOUT
    with subprocess.Popen(
        command,
        stdin=source,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    ) as decoder:
        try:
            while True:
                checkpoint(cancel)
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("Video preview timed out.")
                try:
                    data, _ = decoder.communicate(timeout=min(remaining, 0.15))
                    break
                except subprocess.TimeoutExpired:
                    continue
        finally:
            if decoder.poll() is None:
                decoder.kill()
                decoder.communicate()
        if decoder.returncode or not data or len(data) % FRAME_BYTES:
            raise ValueError(
                "Could not decode a preview from this video with the installed FFmpeg."
            )
    if len(data) > FRAME_BYTES * PREVIEW_FPS * PREVIEW_SECONDS:
        raise ValueError("Video preview exceeded its frame limit.")
    return data
