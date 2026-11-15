"""Routes for uploading an image and reading it back."""

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, File, Query, UploadFile, status
from fastapi.responses import FileResponse

from src.auth.deps import CurrentPrincipal, Db, OptionalPrincipal
from src.auth.rate_limit import enforce_rate_limit
from src.chat.attachments import can_view
from src.media import images, service, variants
from src.media.focus import FocusRequest
from src.media.schemas import MediaResponse
from src.media.sniff import MAX_VIDEO_BYTES, is_video
from src.media.storage import get_media_root
from src.validation import Uuid7

router = APIRouter(tags=["media"])

UPLOAD_LIMIT = 60
UPLOAD_WINDOW = 60 * 60
PUBLIC_CACHE = "public, max-age=86400"
PRIVATE_CACHE = "private, max-age=3600"
IMMUTABLE_CACHE = "public, max-age=31536000, immutable"
MAX_WIDTH = 4096
MediaRoot = Annotated[Path, Depends(get_media_root)]


@router.post("/media", status_code=status.HTTP_201_CREATED)
def upload_media(
    file: Annotated[UploadFile, File()],
    principal: CurrentPrincipal,
    db: Db,
    root: MediaRoot,
) -> MediaResponse:
    enforce_rate_limit(
        db, f"media-upload:{principal.user.id}", UPLOAD_LIMIT, UPLOAD_WINDOW
    )
    # One byte more than the largest limit is enough to tell a too large file apart.
    data = file.file.read(MAX_VIDEO_BYTES + 1)
    asset = service.store_upload(db, root, principal.user.id, data, file.filename)
    return MediaResponse.from_asset(asset)


@router.put("/media/{asset_id}/focus")
def put_media_focus(
    asset_id: Uuid7, payload: FocusRequest, principal: CurrentPrincipal, db: Db
) -> MediaResponse:
    """Move the spot that crops keep in view. The picture's URLs do not change,
    because the crop happens where the picture is drawn, not in the file."""
    asset = service.set_focus(db, asset_id, principal.user.id, payload.x, payload.y)
    return MediaResponse.from_asset(asset)


@router.get("/media/{asset_id}/file")
def get_media_file(
    asset_id: Uuid7,
    principal: OptionalPrincipal,
    db: Db,
    root: MediaRoot,
    w: Annotated[int | None, Query(ge=1, le=MAX_WIDTH)] = None,
) -> FileResponse:
    """A picture is served as the stored WebP variant that covers width w, or the
    largest one without w. Video and undecodable files are served as uploaded."""
    viewer_id = principal.user.id if principal else None
    asset = service.load_visible(
        db, asset_id, viewer_id, lambda item: can_view(db, item, viewer_id)
    )
    public = asset.visibility == service.PUBLIC
    mime = asset.mime
    headers = {"X-Content-Type-Options": "nosniff"}
    width = None
    if not is_video(mime):
        width = images.pick_width(service.picture_widths(db, root, asset), w)
    # Everything the response needs is read now: the session closes before the file
    # streams, so a slow or paused client never holds a database connection.
    path = (
        variants.variant_path(root, asset.asset_id, width)
        if width is not None
        else service.stored_file(root, asset)
    )
    db.close()
    if width is not None:
        # A variant never changes for its URL, so browsers may keep it for good.
        headers["Cache-Control"] = IMMUTABLE_CACHE if public else PRIVATE_CACHE
        return FileResponse(path, media_type=variants.VARIANT_MIME, headers=headers)
    headers["Cache-Control"] = PUBLIC_CACHE if public else PRIVATE_CACHE
    return FileResponse(path, media_type=mime, headers=headers)
