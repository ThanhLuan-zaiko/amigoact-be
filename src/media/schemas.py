"""Request and response bodies of the media API."""

import uuid
from datetime import datetime

from pydantic import BaseModel

from src.media.focus import Focus, focus_of
from src.media.video_info import VideoInfo, video_info_of
from src.models.media import MediaAsset
from src.organizations.schemas import StrictRequest
from src.validation import Uuid7


def placeholder_of(asset: MediaAsset) -> str | None:
    value = (asset.metadata_json or {}).get("placeholder")
    return value if isinstance(value, str) else None


class MediaResponse(BaseModel):
    id: uuid.UUID
    # Relative to the API, so the frontend adds its own origin. Add ?w=<px> for a
    # picture resized to cover that width.
    url: str
    mime: str
    size_bytes: int
    visibility: str
    created_at: datetime
    # Pixel size and blurred preview; a video gets them from its poster once ready.
    width: int | None
    height: int | None
    placeholder: str | None
    # Spot that crops keep in view, from 0 to 1 from the top left, or null.
    focus: Focus | None
    # Transcoding state and copies of a video; null for pictures.
    video: VideoInfo | None

    @classmethod
    def from_asset(cls, asset: MediaAsset) -> MediaResponse:
        return cls(
            id=asset.asset_id,
            url=f"/media/{asset.asset_id}/file",
            mime=asset.mime or "application/octet-stream",
            size_bytes=asset.size_bytes or 0,
            visibility=asset.visibility,
            created_at=asset.created_at,
            width=asset.width,
            height=asset.height,
            placeholder=placeholder_of(asset),
            focus=focus_of(asset),
            video=video_info_of(asset),
        )


class AttachRequest(StrictRequest):
    # Null removes the current picture.
    asset_id: Uuid7 | None
