"""The video job queue: one job per uploaded video, kept in media_assets itself.

State lives in metadata_json["video"]:
  {"status": "pending" | "processing" | "ready" | "failed", "attempts": n,
   "started": <epoch seconds>, "qualities": [480, 720], "hls": bool, "duration": s,
   "dir": <version folder of the current copies, see transcode.py>}

A worker claims the oldest pending video with FOR UPDATE SKIP LOCKED, so several
workers never take the same one. A job left "processing" by a crashed worker is
taken again once it is older than the stale limit. Until a video is ready, the
original upload is served, so nothing waits on the queue.
"""

import logging
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import Float, and_, or_, select
from sqlalchemy.orm import Session

from src.media import focus, images, storage, transcode, variants
from src.media.service import ACTIVE
from src.media.transcode import Tools, TranscodeFailed
from src.media.video_info import FAILED, PENDING, PROCESSING, READY, video_state
from src.media.video_plan import VideoRejected
from src.models.media import MediaAsset
from src.realtime import bus
from src.realtime.names import user_topic

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 2
EVENT = "media.video"


@dataclass(frozen=True)
class Claim:
    asset_id: uuid.UUID
    mime: str
    storage_key: str
    attempts: int


def with_video(metadata: dict[str, Any] | None, **state: Any) -> dict[str, Any]:
    """A new dict, so SQLAlchemy sees the JSONB column change."""
    return {**(metadata or {}), "video": state}


def _claimable(now: float, stale_after: float) -> Any:
    state = MediaAsset.metadata_json["video"]
    status = state["status"].astext
    started = state["started"].astext.cast(Float)
    return and_(
        MediaAsset.mime.like("video/%"),
        MediaAsset.upload_status == ACTIVE,
        MediaAsset.storage_key.is_not(None),
        or_(
            # Videos uploaded before the queue existed have no state yet.
            MediaAsset.metadata_json.is_(None),
            status.is_(None),
            status == PENDING,
            and_(status == PROCESSING, started < now - stale_after),
        ),
    )


def claim_next(
    db: Session,
    now: float,
    stale_after: float,
    uploader_id: uuid.UUID | None = None,
) -> Claim | None:
    """Take the oldest waiting video and mark it processing, then commit.

    uploader_id limits the queue to one person's uploads, as the tests need.
    """
    condition = _claimable(now, stale_after)
    if uploader_id is not None:
        condition = and_(condition, MediaAsset.uploader_id == uploader_id)
    while True:
        asset = db.scalars(
            select(MediaAsset)
            .where(condition)
            .order_by(MediaAsset.created_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        ).first()
        if asset is None or asset.storage_key is None or asset.mime is None:
            db.commit()
            return None
        attempts = int(video_state(asset).get("attempts", 0)) + 1
        if attempts > MAX_ATTEMPTS:
            asset.metadata_json = with_video(
                asset.metadata_json, status=FAILED, attempts=attempts - 1
            )
            db.commit()
            continue
        asset.metadata_json = with_video(
            asset.metadata_json, status=PROCESSING, attempts=attempts, started=now
        )
        db.commit()
        return Claim(asset.asset_id, asset.mime, asset.storage_key, attempts)


def _locked_active(db: Session, asset_id: uuid.UUID) -> MediaAsset | None:
    asset = db.get(MediaAsset, asset_id, with_for_update=True)
    return asset if asset is not None and asset.upload_status == ACTIVE else None


def _finish_failed(db: Session, claim: Claim, retry: bool) -> str:
    asset = _locked_active(db, claim.asset_id)
    status = PENDING if retry and claim.attempts < MAX_ATTEMPTS else FAILED
    if asset is not None:
        asset.metadata_json = with_video(
            asset.metadata_json, status=status, attempts=claim.attempts
        )
    db.commit()
    return status


def _store_poster(root: Path, asset: MediaAsset, poster: bytes) -> None:
    """The poster frame becomes picture variants, served by GET /media/{id}/poster."""
    try:
        processed = images.process(poster)
    except images.ImageRejected:
        return
    variants.write_variants(root, asset.asset_id, processed.variants)
    metadata = {**(asset.metadata_json or {}), "placeholder": processed.placeholder}
    if focus.focus_of(asset) is None:
        x, y = processed.focus
        metadata = focus.with_focus(metadata, x, y, focus.AUTO)
    asset.metadata_json = metadata


def run_job(db: Session, root: Path, tools: Tools, claim: Claim) -> str:
    """Transcode one claimed video and record the result. Returns the new status."""
    source = storage.file_path(root, claim.storage_key)
    try:
        result = transcode.transcode(tools, root, claim.asset_id, source, claim.mime)
    except VideoRejected as error:
        logger.warning("Video %s cannot be used: %s", claim.asset_id, error)
        return _notify(db, claim, _finish_failed(db, claim, retry=False))
    except TranscodeFailed as error:
        logger.warning("Video %s failed to transcode: %s", claim.asset_id, error)
        return _notify(db, claim, _finish_failed(db, claim, retry=True))
    asset = _locked_active(db, claim.asset_id)
    if asset is None:
        # Deleted by the cleanup while it was being transcoded.
        db.commit()
        transcode.remove_video(root, claim.asset_id)
        variants.remove_variants(root, claim.asset_id)
        return FAILED
    _store_poster(root, asset, result.poster)
    asset.width, asset.height = result.probe.width, result.probe.height
    asset.metadata_json = with_video(
        asset.metadata_json,
        status=READY,
        attempts=claim.attempts,
        qualities=[rendition.tier for rendition in result.renditions],
        hls=result.hls,
        duration=round(result.probe.duration, 2),
        dir=result.version,
    )
    db.commit()
    transcode.prune_versions(root, claim.asset_id, result.version)
    return _notify(db, claim, READY)


def _notify(db: Session, claim: Claim, status: str) -> str:
    """Tell the uploader's open pages, which refetch and swap in the new copies."""
    uploader = db.scalar(
        select(MediaAsset.uploader_id).where(MediaAsset.asset_id == claim.asset_id)
    )
    db.commit()
    if uploader is not None:
        bus.publish(
            user_topic(uploader),
            {"type": EVENT, "id": str(claim.asset_id), "status": status},
        )
    return status


def process_one(db: Session, root: Path, tools: Tools, stale_after: float) -> bool:
    """Run the next job if there is one. True when a job ran."""
    claim = claim_next(db, time.time(), stale_after)
    if claim is None:
        return False
    run_job(db, root, tools, claim)
    return True
