"""Shared steps for the video queue tests. ffmpeg is replaced by a fake that writes
the files the real transcoder would, so these tests run anywhere."""

import time
import uuid
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from src.app import app
from src.media import transcode, video_jobs, video_plan
from src.media.transcode import Result, Tools
from src.media.video_plan import Probe
from tests.media_helpers import MP4, picture

TOOLS = Tools("ffmpeg", "ffprobe", 60)
PROBE = Probe(1280, 720, 30.0, True)


def video_bytes() -> bytes:
    return MP4 + uuid.uuid4().bytes


def fake_transcode(
    tools: Tools, root: Path, asset_id: uuid.UUID, source: Path, mime: str
) -> Result:
    version = uuid.uuid4().hex[:12]
    folder = transcode.version_dir(root, asset_id, version)
    renditions = video_plan.renditions_for(PROBE)
    for rendition in renditions:
        segments = folder / transcode.HLS_DIR / rendition.name
        segments.mkdir(parents=True, exist_ok=True)
        (folder / f"{rendition.name}.mp4").write_bytes(rendition.name.encode())
        (segments / "index.m3u8").write_text("#EXTM3U\n", encoding="ascii")
        (segments / "init.mp4").write_bytes(b"init")
        (segments / "seg00001.m4s").write_bytes(b"segment")
    (folder / transcode.HLS_DIR / "master.m3u8").write_text(
        video_plan.master_playlist(renditions), encoding="ascii"
    )
    return Result(PROBE, renditions, True, picture("JPEG", 64, 36), version)


def broken_transcode(*_: object) -> Result:
    raise transcode.TranscodeFailed("encoder crashed")


def use_fake(monkeypatch: pytest.MonkeyPatch, fake: object = fake_transcode) -> None:
    monkeypatch.setattr(transcode, "transcode", fake)


def run_queue(
    media_root: Path, user_id: str, *, now: float | None = None
) -> str | None:
    """Claim and run the next video of one uploader. Returns its new status."""
    with Session(app.state.engine) as db:
        claim = video_jobs.claim_next(
            db, now or time.time(), 3600, uploader_id=uuid.UUID(user_id)
        )
        if claim is None:
            return None
        return video_jobs.run_job(db, media_root, TOOLS, claim)
