"""Guards for the video routes and queue: privacy, path names, and lost uploads."""

import shutil
import uuid
from collections.abc import Callable
from pathlib import Path

import pytest
from sqlalchemy import update

from src.app import app
from src.media import transcode, video_plan
from src.media.video_plan import VideoRejected
from src.models.media import MediaAsset
from tests.activity_helpers import user
from tests.conftest import ApiContext
from tests.media_helpers import db_row, uploaded
from tests.video_helpers import run_queue, use_fake, video_bytes

Bearer = Callable[[str], dict[str, str]]

needs_ffmpeg = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg is not installed",
)


def test_private_video_files_stay_private(
    api: ApiContext, bearer: Bearer, media_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_fake(monkeypatch)
    owner, owner_id = user(api, bearer, "vidowner")
    stranger, _ = user(api, bearer, "vidstranger")
    asset_id = uploaded(api, owner, video_bytes())["id"]
    run_queue(media_root, owner_id)

    for path in (
        f"/media/{asset_id}/video",
        f"/media/{asset_id}/poster",
        f"/media/{asset_id}/hls/master.m3u8",
        f"/media/{asset_id}/hls/r720/seg00001.m4s",
    ):
        response = api.client.get(path, headers=stranger)
        assert response.status_code == 404, path
        assert response.json()["detail"] == "media_not_found"


@pytest.mark.parametrize(
    "name", ["..%2Fr720.mp4", "r720/..%2F..%2Fx", "poster.jpg", "r720/seg1.m4s"]
)
def test_hls_route_refuses_other_names(
    api: ApiContext,
    bearer: Bearer,
    media_root: Path,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
) -> None:
    use_fake(monkeypatch)
    owner, owner_id = user(api, bearer, "hlsnames")
    asset_id = uploaded(api, owner, video_bytes())["id"]
    run_queue(media_root, owner_id)

    response = api.client.get(f"/media/{asset_id}/hls/{name}", headers=owner)

    assert response.status_code == 404


def test_picture_has_no_video_routes(
    api: ApiContext, bearer: Bearer, media_root: Path
) -> None:
    owner, _ = user(api, bearer, "picnovideo")
    asset_id = uploaded(api, owner)["id"]

    assert api.client.get(f"/media/{asset_id}/video", headers=owner).status_code == 404
    assert api.client.get(f"/media/{asset_id}/poster", headers=owner).status_code == 404


@pytest.mark.parametrize("quality", ["0", "100", "4320", "hd"])
def test_out_of_range_quality_is_a_validation_error(
    api: ApiContext, bearer: Bearer, media_root: Path, quality: str
) -> None:
    owner, _ = user(api, bearer, "quality")
    asset_id = uploaded(api, owner, video_bytes())["id"]

    response = api.client.get(f"/media/{asset_id}/video?q={quality}", headers=owner)

    assert response.status_code == 422


def test_video_deleted_while_transcoding_leaves_no_files(
    api: ApiContext, bearer: Bearer, media_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, owner_id = user(api, bearer, "vanished")
    asset_id = uploaded(api, owner, video_bytes())["id"]

    def transcode_then_delete(*args: object) -> transcode.Result:
        from tests.video_helpers import fake_transcode

        result = fake_transcode(*args)  # type: ignore[arg-type]
        with app.state.engine.begin() as connection:
            connection.execute(
                update(MediaAsset)
                .where(MediaAsset.asset_id == uuid.UUID(asset_id))
                .values(upload_status="deleted")
            )
        return result

    use_fake(monkeypatch, transcode_then_delete)

    assert run_queue(media_root, owner_id) == "failed"
    assert not transcode.video_dir(media_root, uuid.UUID(asset_id)).exists()


def test_rejected_video_fails_without_retry(
    api: ApiContext, bearer: Bearer, media_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, owner_id = user(api, bearer, "rejected")
    asset_id = uploaded(api, owner, video_bytes())["id"]

    def reject(*_: object) -> transcode.Result:
        raise VideoRejected("no video stream")

    use_fake(monkeypatch, reject)

    assert run_queue(media_root, owner_id) == "failed"
    row = db_row(MediaAsset, uuid.UUID(asset_id))
    assert row.metadata_json["video"] == {"status": "failed", "attempts": 1}


@needs_ffmpeg
def test_real_ffmpeg_transcodes_a_generated_clip(tmp_path: Path) -> None:
    """Runs only where ffmpeg is installed: encodes a 22 s test pattern end to end."""
    import subprocess

    source = tmp_path / "clip.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=640x360:rate=24:duration=22",
            "-f",
            "lavfi",
            "-i",
            "sine=duration=22",
            "-shortest",
            "-c:v",
            "libx264",
            "-c:a",
            "aac",
            str(source),
        ],
        check=True,
    )
    tools = transcode.Tools("ffmpeg", "ffprobe", 300)
    asset_id = uuid.uuid4()

    result = transcode.transcode(tools, tmp_path, asset_id, source, "video/mp4")

    assert [r.tier for r in result.renditions] == [480]
    assert result.hls and result.poster.startswith(b"\xff\xd8")
    folder = transcode.version_dir(tmp_path, asset_id, result.version)
    assert (folder / "r480.mp4").stat().st_size > 0
    assert (folder / "hls" / "master.m3u8").read_text().startswith("#EXTM3U")
    assert list((folder / "hls" / "r480").glob("seg*.m4s"))
    # Regression: ffmpeg once wrote init.mp4 into the working directory instead.
    assert (folder / "hls" / "r480" / "init.mp4").stat().st_size > 0
    assert not (Path.cwd() / "init.mp4").exists()
    assert (
        video_plan.parse_probe(
            subprocess.run(
                video_plan.probe_command("ffprobe", folder / "r480.mp4", "video/mp4"),
                capture_output=True,
                text=True,
                check=True,
            ).stdout
        ).height
        == 360
    )
