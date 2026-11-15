"""Storing uploads and deciding who may see or attach them."""

import hashlib
import re
import uuid
from collections.abc import Callable
from pathlib import Path

from fastapi import status
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from src.auth.errors import api_error
from src.media import focus, images, storage, variants
from src.media.sniff import (
    MAX_UPLOAD_BYTES,
    MAX_VIDEO_BYTES,
    SNIFF_BYTES,
    detect_image,
    detect_video,
    is_video,
)
from src.models.media import MediaAsset

PUBLIC = "public"
PRIVATE = "private"
ACTIVE = "active"
ROLE_ATTACHMENT = "attachment"
NAME_LENGTH = 255
CONTROL_CHARACTERS = re.compile(r"[\x00-\x1f\x7f]")


def clean_filename(name: str | None) -> str | None:
    """PostgreSQL rejects NUL, so control characters are removed. The name is never used in a path."""
    if not name:
        return None
    cleaned = CONTROL_CHARACTERS.sub("", name).strip()[:NAME_LENGTH]
    return cleaned or None


def store_upload(
    db: Session,
    root: Path,
    user_id: uuid.UUID,
    data: bytes,
    original_name: str | None,
) -> MediaAsset:
    """Same file again by the same person returns the first copy.

    Someone else's copy is not shared, because its visibility belongs to them.
    """
    if not data:
        raise api_error(status.HTTP_400_BAD_REQUEST, "file_empty")
    head = data[:SNIFF_BYTES]
    kind = detect_image(head)
    limit = MAX_UPLOAD_BYTES
    if kind is None:
        kind = detect_video(head)
        limit = MAX_VIDEO_BYTES
    if kind is None:
        raise api_error(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "unsupported_media_type"
        )
    if len(data) > limit:
        code = "video_too_large" if is_video(kind.mime) else "file_too_large"
        raise api_error(status.HTTP_413_CONTENT_TOO_LARGE, code)

    digest = hashlib.sha256(data).hexdigest()
    existing = db.scalar(select(MediaAsset).where(MediaAsset.file_hash == digest))
    if existing is not None and existing.uploader_id == user_id:
        return existing
    processed = None
    if not is_video(kind.mime):
        try:
            processed = images.process(data)
        except images.ImageRejected:
            raise api_error(
                status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "unsupported_media_type"
            ) from None
    asset_id = uuid.uuid7()
    key = storage.new_storage_key(asset_id, kind.extension)
    storage.write_file(root, key, data)
    if processed is not None:
        variants.write_variants(root, asset_id, processed.variants)
    asset = MediaAsset(
        asset_id=asset_id,
        owner_id=user_id,
        owner_type="user",
        # Unique in the table, so another person's identical file is stored without a hash.
        file_hash=None if existing is not None else digest,
        mime=kind.mime,
        size_bytes=len(data),
        role=ROLE_ATTACHMENT,
        uploader_id=user_id,
        storage_key=key,
        backend="local",
        original_name=clean_filename(original_name),
        visibility=PRIVATE,
        upload_status=ACTIVE,
    )
    if processed is not None:
        describe(asset, processed)
    else:
        # Queued for the video worker (video_jobs.py), which imports this module.
        asset.metadata_json = {"video": {"status": "pending", "attempts": 0}}
    db.add(asset)
    try:
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        storage.remove_file(root, key)
        variants.remove_variants(root, asset_id)
        raise
    return asset


def describe(asset: MediaAsset, processed: images.Processed) -> None:
    asset.width = processed.width
    asset.height = processed.height
    x, y = processed.focus
    asset.metadata_json = focus.with_focus(
        {"placeholder": processed.placeholder}, x, y, focus.AUTO
    )


def set_focus(
    db: Session, asset_id: uuid.UUID, user_id: uuid.UUID, x: float, y: float
) -> MediaAsset:
    """Only the uploader moves the focal point, and only of a picture.

    Anyone else's file, or a missing one, is a 404 like every other media route.
    """
    asset = db.get(MediaAsset, asset_id, with_for_update=True)
    if asset is None or asset.upload_status != ACTIVE or asset.uploader_id != user_id:
        raise api_error(status.HTTP_404_NOT_FOUND, "media_not_found")
    reject_video(asset)
    asset.metadata_json = focus.with_focus(asset.metadata_json, x, y, focus.USER)
    db.commit()
    return asset


def guess_missing_focus(db: Session, root: Path, asset: MediaAsset, width: int) -> None:
    """Uploads made before focal points existed get a guess from their smallest copy."""
    path = variants.variant_path(root, asset.asset_id, width)
    try:
        x, y = images.guess_focus(images.decode(path.read_bytes()))
    except images.ImageRejected, OSError:
        return
    # Locked and read again, so a point the uploader set meanwhile is never overwritten.
    db.refresh(asset, with_for_update=True)
    if focus.focus_of(asset) is None:
        asset.metadata_json = focus.with_focus(asset.metadata_json, x, y, focus.AUTO)
    db.commit()


def picture_widths(db: Session, root: Path, asset: MediaAsset) -> list[int]:
    """Stored variant widths of a picture, built on first use for older uploads.

    An older upload also gets its size and placeholder recorded then. A stored file
    that cannot be decoded has no variants, and the caller decides what to serve.
    """
    widths = variants.available_widths(root, asset.asset_id)
    if widths:
        if focus.focus_of(asset) is None:
            guess_missing_focus(db, root, asset, min(widths))
        return widths
    try:
        processed = images.process(stored_file(root, asset).read_bytes())
    except images.ImageRejected:
        return []
    variants.write_variants(root, asset.asset_id, processed.variants)
    if asset.width is None:
        describe(asset, processed)
        db.commit()
    return sorted(processed.variants)


def load_visible(
    db: Session,
    asset_id: uuid.UUID,
    viewer_id: uuid.UUID | None,
    shared_with: Callable[[MediaAsset], bool] | None = None,
) -> MediaAsset:
    """A private file that someone else asks for looks like it does not exist.

    shared_with lets a feature open a private file to more people, as chat does for the
    people in the room the file was sent to.
    """
    asset = db.get(MediaAsset, asset_id)
    if asset is None or asset.upload_status != ACTIVE:
        raise api_error(status.HTTP_404_NOT_FOUND, "media_not_found")
    if asset.visibility == PUBLIC or asset.uploader_id == viewer_id:
        return asset
    if shared_with is None or not shared_with(asset):
        raise api_error(status.HTTP_404_NOT_FOUND, "media_not_found")
    return asset


def reject_video(asset: MediaAsset) -> None:
    """Logos, avatars, and covers must be pictures. Only galleries and posts take video."""
    if is_video(asset.mime):
        raise api_error(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "unsupported_media_type"
        )


def check_attachable(
    db: Session, asset_id: uuid.UUID, user_id: uuid.UUID, *, allow_video: bool = False
) -> MediaAsset:
    """Only the uploader may attach a file. Attaching makes it public, as a logo or photo must be.

    The row is locked until the caller commits, so a cleanup run cannot mark it deleted
    in between. The caller must commit the reference in the same transaction.
    """
    asset = db.get(MediaAsset, asset_id, with_for_update=True)
    if asset is None or asset.upload_status != ACTIVE or asset.uploader_id != user_id:
        raise api_error(status.HTTP_404_NOT_FOUND, "media_not_found")
    if not allow_video:
        reject_video(asset)
    asset.visibility = PUBLIC
    return asset


def stored_file(root: Path, asset: MediaAsset) -> Path:
    if asset.storage_key is None:
        raise api_error(status.HTTP_404_NOT_FOUND, "media_not_found")
    path = storage.file_path(root, asset.storage_key)
    if not path.is_file():
        raise api_error(status.HTTP_404_NOT_FOUND, "media_not_found")
    return path


def owned_asset(
    db: Session, asset_id: uuid.UUID, user_id: uuid.UUID, *, allow_video: bool = False
) -> MediaAsset:
    """Check ownership without changing visibility. Used while a post is still a draft.

    Locks the row like check_attachable, so the cleanup cannot remove it before the commit.
    """
    asset = db.get(MediaAsset, asset_id, with_for_update=True)
    if asset is None or asset.upload_status != ACTIVE or asset.uploader_id != user_id:
        raise api_error(status.HTTP_404_NOT_FOUND, "media_not_found")
    if not allow_video:
        reject_video(asset)
    return asset


def publish_asset(asset: MediaAsset) -> None:
    asset.visibility = PUBLIC
