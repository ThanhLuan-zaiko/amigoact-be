"""What the API tells clients about a video's transcoded copies.

Imports nothing from the media service, so schemas in any module can use it.
"""

from typing import Any, Literal

from pydantic import BaseModel

from src.models.media import MediaAsset

PENDING = "pending"
PROCESSING = "processing"
READY = "ready"
FAILED = "failed"
STATUSES = (PENDING, PROCESSING, READY, FAILED)


class VideoInfo(BaseModel):
    # pending and processing play the original; failed keeps playing it for good.
    status: Literal["pending", "processing", "ready", "failed"]
    # Short-side heights of the MP4 copies at GET /media/{id}/video?q=.
    qualities: list[int]
    # True when GET /media/{id}/hls/master.m3u8 exists.
    hls: bool
    # True when GET /media/{id}/poster exists.
    poster: bool
    duration: float | None


def video_state(asset: MediaAsset) -> dict[str, Any]:
    value = (asset.metadata_json or {}).get("video")
    return value if isinstance(value, dict) else {}


def video_info_of(asset: MediaAsset) -> VideoInfo | None:
    """None for pictures. A video uploaded before the queue existed reads as pending."""
    if not (asset.mime or "").startswith("video/"):
        return None
    state = video_state(asset)
    status = state.get("status")
    status = status if status in STATUSES else PENDING
    ready = status == READY
    qualities = state.get("qualities") if ready else None
    duration = state.get("duration")
    return VideoInfo(
        status=status,
        qualities=[int(t) for t in qualities] if isinstance(qualities, list) else [],
        hls=ready and state.get("hls") is True,
        poster=ready and "placeholder" in (asset.metadata_json or {}),
        duration=float(duration) if isinstance(duration, int | float) else None,
    )
