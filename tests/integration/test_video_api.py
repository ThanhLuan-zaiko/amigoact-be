"""The video queue and GET /media/{asset_id}/video, /poster, and /hls/{name}."""

import uuid
from collections.abc import Callable
from pathlib import Path

import pytest
from sqlalchemy import update
from sqlalchemy.orm import Session

from src.app import app
from src.media import transcode, variants, video_jobs
from src.models.media import MediaAsset
from tests.activity_helpers import user
from tests.conftest import ApiContext
from tests.media_helpers import GRACE_DAYS, age, clean, db_row, uploaded
from tests.video_helpers import broken_transcode, run_queue, use_fake, video_bytes

Bearer = Callable[[str], dict[str, str]]
VIDEO_PATH = "/media/{asset_id}/video"
POSTER_PATH = "/media/{asset_id}/poster"
HLS_PATH = "/media/{asset_id}/hls/{name}"


def test_upload_is_queued_and_plays_the_original_until_ready(
    api: ApiContext, bearer: Bearer, media_root: Path
) -> None:
    headers, _ = user(api, bearer, "queued")
    data = video_bytes()
    body = uploaded(api, headers, data)

    response = api.client.get(VIDEO_PATH.format(asset_id=body["id"]), headers=headers)

    assert body["video"] == {
        "status": "pending",
        "qualities": [],
        "hls": False,
        "poster": False,
        "duration": None,
    }
    assert response.status_code == 200
    assert response.content == data
    assert response.headers["cache-control"].startswith("private")


def test_ready_video_serves_copies_poster_and_hls(
    api: ApiContext, bearer: Bearer, media_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_fake(monkeypatch)
    headers, user_id = user(api, bearer, "ready")
    asset_id = uploaded(api, headers, video_bytes())["id"]

    assert run_queue(media_root, user_id) == "ready"

    row = db_row(MediaAsset, uuid.UUID(asset_id))
    assert (row.width, row.height) == (1280, 720)
    assert row.metadata_json["video"]["qualities"] == [480, 720]
    default = api.client.get(VIDEO_PATH.format(asset_id=asset_id), headers=headers)
    small = api.client.get(
        VIDEO_PATH.format(asset_id=asset_id) + "?q=480", headers=headers
    )
    poster = api.client.get(
        POSTER_PATH.format(asset_id=asset_id) + "?w=320", headers=headers
    )
    master = api.client.get(
        HLS_PATH.format(asset_id=asset_id, name="master.m3u8"), headers=headers
    )
    segment = api.client.get(
        HLS_PATH.format(asset_id=asset_id, name="r480/seg00001.m4s"), headers=headers
    )
    assert default.content == b"r720"
    assert default.headers["content-type"] == "video/mp4"
    assert small.content == b"r480"
    assert poster.headers["content-type"] == "image/webp"
    assert master.headers["content-type"] == "application/vnd.apple.mpegurl"
    assert b"r720/index.m3u8" in master.content
    assert segment.content == b"segment"


def test_ready_video_supports_byte_ranges(
    api: ApiContext, bearer: Bearer, media_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_fake(monkeypatch)
    headers, user_id = user(api, bearer, "ranges")
    asset_id = uploaded(api, headers, video_bytes())["id"]
    run_queue(media_root, user_id)

    response = api.client.get(
        VIDEO_PATH.format(asset_id=asset_id), headers={**headers, "Range": "bytes=1-2"}
    )

    assert response.status_code == 206
    assert response.content == b"72"
    assert response.headers["content-range"] == "bytes 1-2/4"


def test_upload_response_lists_the_copies_once_ready(
    api: ApiContext, bearer: Bearer, media_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_fake(monkeypatch)
    headers, user_id = user(api, bearer, "listing")
    data = video_bytes()
    uploaded(api, headers, data)
    run_queue(media_root, user_id)

    again = uploaded(api, headers, data)

    assert again["video"]["status"] == "ready"
    assert again["video"]["hls"] is True
    assert again["video"]["poster"] is True
    assert again["video"]["duration"] == 30.0


def test_failed_transcode_is_retried_then_given_up(
    api: ApiContext, bearer: Bearer, media_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_fake(monkeypatch, broken_transcode)
    headers, user_id = user(api, bearer, "retry")
    data = video_bytes()
    asset_id = uploaded(api, headers, data)["id"]

    assert run_queue(media_root, user_id) == "pending"
    assert run_queue(media_root, user_id) == "failed"
    assert run_queue(media_root, user_id) is None

    response = api.client.get(VIDEO_PATH.format(asset_id=asset_id), headers=headers)
    assert response.content == data


def test_stale_processing_job_is_taken_again(
    api: ApiContext, bearer: Bearer, media_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_fake(monkeypatch, broken_transcode)
    headers, user_id = user(api, bearer, "stale")
    asset_id = uploaded(api, headers, video_bytes())["id"]
    # A worker claims the video at t=1000 and dies without finishing.
    with Session(app.state.engine) as db:
        claim = video_jobs.claim_next(db, 1000.0, 60, uploader_id=uuid.UUID(user_id))
    assert claim is not None and str(claim.asset_id) == asset_id
    use_fake(monkeypatch)

    # run_queue treats jobs older than an hour as lost.
    assert run_queue(media_root, user_id, now=1030.0) is None
    assert run_queue(media_root, user_id, now=5000.0) == "ready"


def test_cleanup_removes_the_transcoded_files(
    api: ApiContext, bearer: Bearer, media_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_fake(monkeypatch)
    headers, user_id = user(api, bearer, "sweepvideo")
    asset_id = uploaded(api, headers, video_bytes())["id"]
    run_queue(media_root, user_id)
    age(asset_id, GRACE_DAYS + 1)

    clean(media_root, user_id, apply=True)

    assert not transcode.video_dir(media_root, uuid.UUID(asset_id)).exists()
    assert not variants.variant_dir(media_root, uuid.UUID(asset_id)).exists()


def test_a_second_run_writes_a_new_version_and_prunes_the_old(
    api: ApiContext, bearer: Bearer, media_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression: replacing a folder in place failed on Windows while a copy was being
    streamed. Each run now writes a new version folder and drops the older ones."""
    use_fake(monkeypatch)
    headers, user_id = user(api, bearer, "versions")
    asset_id = uploaded(api, headers, video_bytes())["id"]
    run_queue(media_root, user_id)
    first = db_row(MediaAsset, uuid.UUID(asset_id)).metadata_json["video"]["dir"]
    with app.state.engine.begin() as connection:
        connection.execute(
            update(MediaAsset)
            .where(MediaAsset.asset_id == uuid.UUID(asset_id))
            .values(metadata_json={"video": {"status": "pending", "attempts": 0}})
        )

    assert run_queue(media_root, user_id) == "ready"

    second = db_row(MediaAsset, uuid.UUID(asset_id)).metadata_json["video"]["dir"]
    folders = [
        p.name for p in transcode.video_dir(media_root, uuid.UUID(asset_id)).iterdir()
    ]
    assert second != first
    assert folders == [second]
    response = api.client.get(VIDEO_PATH.format(asset_id=asset_id), headers=headers)
    assert response.content == b"r720"
