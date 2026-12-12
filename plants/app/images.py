"""Plant photo storage.

Photos are saved under the plants instance folder (already a Docker volume, so
they survive updates) with a random filename. The file type is decided by the
file's own bytes, never by the name or content type the browser sent, because
the files are served back from our own origin.
"""

import os
import uuid

from flask import current_app

from .db import INSTANCE_FOLDER

MAX_IMAGE_BYTES = 8 * 1024 * 1024
IMAGE_TYPES_TEXT = "JPEG, PNG, GIF or WebP"


def upload_folder():
    """Folder holding the photos. Tests point PLANTS_UPLOAD_FOLDER at a temp dir."""
    folder = current_app.config.get("PLANTS_UPLOAD_FOLDER") or os.path.join(INSTANCE_FOLDER, "uploads")
    os.makedirs(folder, exist_ok=True)
    return folder


def _detect_extension(head: bytes):
    """Returns the file extension for a supported image type, or None."""
    if head.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return ".gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return ".webp"
    return None


def save_image(file_storage):
    """Validates and stores an uploaded photo; returns the new filename.

    Raises ValueError (with a user-readable message) for unsupported or
    oversized files.
    """
    data = file_storage.read(MAX_IMAGE_BYTES + 1)

    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError(f"The photo is larger than {MAX_IMAGE_BYTES // (1024 * 1024)} MB.")

    extension = _detect_extension(data[:12])
    if extension is None:
        raise ValueError(f"The photo must be a {IMAGE_TYPES_TEXT} file.")

    filename = uuid.uuid4().hex + extension
    with open(os.path.join(upload_folder(), filename), "wb") as f:
        f.write(data)
    return filename


def delete_image(filename):
    """Removes a stored photo. Missing files and empty names are ignored."""
    if not filename:
        return
    try:
        os.remove(os.path.join(upload_folder(), os.path.basename(filename)))
    except FileNotFoundError:
        pass
