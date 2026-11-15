"""Routes that serve transcoded videos: MP4 copies, the poster frame, and HLS files.

Access is checked on every request with the same rule as GET /media/{id}/file, so a
private chat video's segments stay private too.
"""

import re
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import FileResponse

from src.auth.deps import Db, OptionalPrincipal
from src.auth.errors import api_error
from src.chat.attachments import can_view
from src.media import images, service, transcode, variants
from src.media.sniff import is_video
from src.media.storage import get_media_root
from src.media.video_info import READY, video_state
from src.models.media import MediaAsset
from src.validation import Uuid7

router = APIRouter(tags=["media"])

MediaRoot = Annotated[Path, Depends(get_media_root)]
IMMUTABLE = "public, max-age=31536000, immutable"
PRIVATE = "private, max-age=3600"
# The original stands in until the copies are ready, then the same URL changes.
WAITING = "public, max-age=60"
DEFAULT_TIER = 720
# master.m3u8, or one rendition's playlist, init segment, or media segment.
HLS_FILE = re.compile(r"master\.m3u8|r\d{3,4}/(?:index\.m3u8|init\.mp4|seg\d{5}\.m4s)")
HLS_TYPES = {
    ".m3u8": transcode.PLAYLIST_MIME,
    ".mp4": transcode.MP4_MIME,
    ".m4s": transcode.SEGMENT_MIME,
}


def _visible_video(db: Db, asset_id: Uuid7, principal: OptionalPrincipal) -> MediaAsset:
    viewer_id = principal.user.id if principal else None
    asset = service.load_visible(
        db, asset_id, viewer_id, lambda item: can_view(db, item, viewer_id)
    )
    if not is_video(asset.mime):
        raise api_error(status.HTTP_404_NOT_FOUND, "media_not_found")
    # End the transaction before streaming: a paused player can hold a response open
    # for minutes, and it must not hold a database connection all that time.
    db.close()
    return asset


def _cache(asset: MediaAsset, ready: str) -> str:
    return ready if asset.visibility == service.PUBLIC else PRIVATE


def pick_tier(qualities: list[int], wanted: int | None) -> int | None:
    """The largest copy not above the request (720p by default), else the smallest."""
    if not qualities:
        return None
    limit = wanted or DEFAULT_TIER
    fitting = [tier for tier in qualities if tier <= limit]
    return max(fitting) if fitting else min(qualities)


def _ready_version(state: dict[str, object]) -> str | None:
    """The folder of the current copies, when the video is ready."""
    version = state.get("dir")
    if state.get("status") != READY or not isinstance(version, str):
        return None
    return version if transcode.VERSION.fullmatch(version) else None


def _headers(cache: str) -> dict[str, str]:
    return {"X-Content-Type-Options": "nosniff", "Cache-Control": cache}


@router.get("/media/{asset_id}/video")
def get_video(
    asset_id: Uuid7,
    principal: OptionalPrincipal,
    db: Db,
    root: MediaRoot,
    q: Annotated[int | None, Query(ge=144, le=2160)] = None,
) -> FileResponse:
    """A transcoded MP4 copy, or the original upload while the copies are not ready."""
    asset = _visible_video(db, asset_id, principal)
    state = video_state(asset)
    version = _ready_version(state)
    qualities = state.get("qualities") if version else None
    tier = pick_tier([int(t) for t in qualities or []], q)
    if tier is not None and version is not None:
        path = transcode.rendition_path(root, asset.asset_id, version, tier)
        if path.is_file():
            return FileResponse(
                path,
                media_type=transcode.MP4_MIME,
                headers=_headers(_cache(asset, IMMUTABLE)),
            )
    return FileResponse(
        service.stored_file(root, asset),
        media_type=asset.mime,
        headers=_headers(_cache(asset, WAITING)),
    )


@router.get("/media/{asset_id}/poster")
def get_poster(
    asset_id: Uuid7,
    principal: OptionalPrincipal,
    db: Db,
    root: MediaRoot,
    w: Annotated[int | None, Query(ge=1, le=4096)] = None,
) -> FileResponse:
    """The still frame shown before a video plays, in the same sizes as a picture."""
    asset = _visible_video(db, asset_id, principal)
    width = images.pick_width(variants.available_widths(root, asset.asset_id), w)
    if width is None:
        raise api_error(status.HTTP_404_NOT_FOUND, "media_not_found")
    return FileResponse(
        variants.variant_path(root, asset.asset_id, width),
        media_type=variants.VARIANT_MIME,
        headers=_headers(_cache(asset, IMMUTABLE)),
    )


@router.get("/media/{asset_id}/hls/{name:path}")
def get_hls_file(
    asset_id: Uuid7, name: str, principal: OptionalPrincipal, db: Db, root: MediaRoot
) -> FileResponse:
    """Files of the HLS stream. Only names the transcoder writes are accepted."""
    if HLS_FILE.fullmatch(name) is None:
        raise api_error(status.HTTP_404_NOT_FOUND, "media_not_found")
    asset = _visible_video(db, asset_id, principal)
    state = video_state(asset)
    version = _ready_version(state)
    if version is None or not state.get("hls"):
        raise api_error(status.HTTP_404_NOT_FOUND, "media_not_found")
    path = transcode.hls_dir(root, asset.asset_id, version) / name
    if not path.is_file():
        raise api_error(status.HTTP_404_NOT_FOUND, "media_not_found")
    return FileResponse(
        path,
        media_type=HLS_TYPES[path.suffix],
        headers=_headers(_cache(asset, IMMUTABLE)),
    )
