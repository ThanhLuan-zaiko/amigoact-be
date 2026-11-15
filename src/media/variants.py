"""Resized copies of stored pictures on the local disk.

Layout:
  <media_root>/variants/<asset_id>/w<width>.webp

The original upload stays at <media_root>/<asset_id>.<ext> as the master copy and is
never served for a picture, because it may carry EXIF data such as GPS coordinates.
Folder and file names come from the asset UUID and an integer width only.
"""

import os
import re
import shutil
import uuid
from pathlib import Path

VARIANT_DIR = "variants"
VARIANT_FILE = re.compile(r"w(\d{1,5})\.webp")
VARIANT_MIME = "image/webp"


def variant_dir(root: Path, asset_id: uuid.UUID) -> Path:
    return root / VARIANT_DIR / str(asset_id)


def variant_path(root: Path, asset_id: uuid.UUID, width: int) -> Path:
    return variant_dir(root, asset_id) / f"w{int(width)}.webp"


def write_variants(root: Path, asset_id: uuid.UUID, variants: dict[int, bytes]) -> None:
    """Each file is written beside its final name and then renamed, so a reader never
    sees half a file, even when two requests build the same sizes at once."""
    folder = variant_dir(root, asset_id)
    folder.mkdir(parents=True, exist_ok=True)
    for width, data in variants.items():
        final = variant_path(root, asset_id, width)
        partial = folder / f".{uuid.uuid4().hex}.part"
        partial.write_bytes(data)
        os.replace(partial, final)


def available_widths(root: Path, asset_id: uuid.UUID) -> list[int]:
    folder = variant_dir(root, asset_id)
    if not folder.is_dir():
        return []
    widths = []
    for entry in folder.iterdir():
        match = VARIANT_FILE.fullmatch(entry.name)
        if match is not None and entry.is_file():
            widths.append(int(match.group(1)))
    return sorted(widths)


def remove_variants(root: Path, asset_id: uuid.UUID) -> None:
    shutil.rmtree(variant_dir(root, asset_id), ignore_errors=True)
