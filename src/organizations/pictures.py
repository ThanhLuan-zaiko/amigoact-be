"""Logo and cover of an organization: attaching an upload and building its URL."""

import uuid
from typing import Any

from sqlalchemy.orm import Session

from src.media import service as media_service
from src.media.focus import Focus, focus_of
from src.models.media import MediaAsset
from src.models.organizations import Organization


def picture_url(media_id: uuid.UUID | None) -> str | None:
    """Relative path, so the frontend can serve the picture from its own origin."""
    return f"/media/{media_id}/file" if media_id is not None else None


def _focus(media_id: uuid.UUID | None, asset: MediaAsset | None) -> Focus | None:
    # A relationship loaded before the id changed in this session is ignored.
    if media_id is None or asset is None or asset.asset_id != media_id:
        return None
    return focus_of(asset)


def picture_fields(org: Organization) -> dict[str, Any]:
    """The logo and cover URLs with their focal points, for organization responses."""
    return {
        "logo_url": picture_url(org.logo_media_id),
        "cover_url": picture_url(org.cover_media_id),
        "logo_focus": _focus(org.logo_media_id, org.logo_asset),
        "cover_focus": _focus(org.cover_media_id, org.cover_asset),
    }


def attach_picture(
    db: Session, asset_id: uuid.UUID | None, user_id: uuid.UUID
) -> uuid.UUID | None:
    """Only the uploader may attach a picture. A missing or foreign asset is a 404."""
    if asset_id is None:
        return None
    return media_service.check_attachable(db, asset_id, user_id).asset_id
