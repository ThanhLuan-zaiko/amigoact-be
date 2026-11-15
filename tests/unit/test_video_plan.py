"""Video planning: probe parsing, copies, ffmpeg commands, playlists. No ffmpeg needed."""

import json
import uuid
from pathlib import Path
from typing import Any

import pytest

from src.media import video_plan
from src.media.video_info import video_info_of
from src.media.video_plan import Probe, VideoRejected
from src.media.video_router import HLS_FILE, pick_tier
from src.models.media import MediaAsset


def probe_json(
    width: int = 1920,
    height: int = 1080,
    duration: str = "30.5",
    audio: bool = True,
    **video: Any,
) -> str:
    streams: list[dict[str, Any]] = [
        {"codec_type": "video", "width": width, "height": height, **video}
    ]
    if audio:
        streams.append({"codec_type": "audio"})
    return json.dumps({"streams": streams, "format": {"duration": duration}})


def test_parse_probe_reads_size_duration_and_audio() -> None:
    assert video_plan.parse_probe(probe_json()) == Probe(1920, 1080, 30.5, True)
    assert not video_plan.parse_probe(probe_json(audio=False)).has_audio


@pytest.mark.parametrize(
    "rotation",
    [
        {"side_data_list": [{"rotation": -90}]},
        {"tags": {"rotate": "90"}},
    ],
)
def test_rotated_phone_video_is_portrait(rotation: dict[str, Any]) -> None:
    found = video_plan.parse_probe(probe_json(1920, 1080, **rotation))

    assert (found.width, found.height) == (1080, 1920)


@pytest.mark.parametrize(
    "raw",
    [
        "not json",
        json.dumps({"streams": [{"codec_type": "audio"}], "format": {}}),
        probe_json(duration="0"),
        probe_json(duration=str(video_plan.MAX_SECONDS + 1)),
        probe_json(width=8000, height=4000),
    ],
)
def test_unusable_videos_are_rejected(raw: str) -> None:
    with pytest.raises(VideoRejected):
        video_plan.parse_probe(raw)


def test_copies_never_exceed_the_source_and_follow_the_short_side() -> None:
    landscape = video_plan.renditions_for(Probe(1920, 1080, 10, True))
    portrait = video_plan.renditions_for(Probe(1080, 1920, 10, True))
    small = video_plan.renditions_for(Probe(426, 240, 10, True))

    assert [(r.tier, r.width, r.height) for r in landscape] == [
        (480, 854, 480),
        (720, 1280, 720),
        (1080, 1920, 1080),
    ]
    assert [(r.width, r.height) for r in portrait][1] == (720, 1280)
    assert [(r.tier, r.width, r.height) for r in small] == [(480, 426, 240)]


def test_hls_only_for_longer_videos() -> None:
    assert video_plan.wants_hls(Probe(640, 360, 25, True))
    assert not video_plan.wants_hls(Probe(640, 360, 8, True))


def test_commands_name_the_demuxer_and_allow_only_local_files() -> None:
    found = Probe(1280, 720, 30, False)
    rendition = video_plan.renditions_for(found)[0]
    commands = [
        video_plan.probe_command("ffprobe", Path("in"), "video/webm"),
        video_plan.transcode_command(
            "ffmpeg", Path("in"), "video/webm", Path("out.mp4"), rendition, found
        ),
        video_plan.poster_command(
            "ffmpeg", Path("in"), "video/webm", Path("p.jpg"), found
        ),
    ]
    for command in commands:
        assert command[command.index("-f") + 1] == "matroska"
        assert command[command.index("-protocol_whitelist") + 1] == "file"
        assert "-hide_banner" in command
    assert "-nostdin" not in commands[0]
    assert all("-nostdin" in command for command in commands[1:])
    encode = commands[1]
    assert "-an" in encode
    assert encode[encode.index("-vf") + 1] == "scale=854:480"
    assert "+faststart" in encode
    assert encode[encode.index("-map_metadata") + 1] == "-1"


def test_master_playlist_lists_every_copy() -> None:
    renditions = video_plan.renditions_for(Probe(1280, 720, 30, True))

    playlist = video_plan.master_playlist(renditions)

    assert playlist.startswith("#EXTM3U\n")
    assert "BANDWIDTH=1328000,RESOLUTION=854x480\nr480/index.m3u8" in playlist
    assert "RESOLUTION=1280x720\nr720/index.m3u8" in playlist


@pytest.mark.parametrize(
    ("qualities", "wanted", "expected"),
    [
        ([480, 720, 1080], None, 720),
        ([480, 720, 1080], 1080, 1080),
        ([480, 720, 1080], 600, 480),
        ([720, 1080], 360, 720),
        ([], 720, None),
    ],
)
def test_pick_tier(
    qualities: list[int], wanted: int | None, expected: int | None
) -> None:
    assert pick_tier(qualities, wanted) == expected


@pytest.mark.parametrize(
    ("name", "allowed"),
    [
        ("master.m3u8", True),
        ("r720/index.m3u8", True),
        ("r480/init.mp4", True),
        ("r1080/seg00012.m4s", True),
        ("../r720.mp4", False),
        ("r720/../../x.png", False),
        ("r720/seg1.m4s", False),
        ("master.m3u8/extra", False),
    ],
)
def test_only_transcoder_names_are_served(name: str, allowed: bool) -> None:
    assert (HLS_FILE.fullmatch(name) is not None) is allowed


def test_video_info_reads_the_state() -> None:
    ready = MediaAsset(
        owner_type="user",
        mime="video/mp4",
        metadata_json={
            "placeholder": "data:x",
            "video": {
                "status": "ready",
                "qualities": [480, 720],
                "hls": True,
                "duration": 12,
            },
        },
    )
    older = MediaAsset(owner_type="user", mime="video/webm", metadata_json=None)
    picture = MediaAsset(owner_type="user", mime="image/png")

    info = video_info_of(ready)

    assert info is not None
    assert (info.status, info.qualities, info.hls, info.poster) == (
        "ready",
        [480, 720],
        True,
        True,
    )
    older_info = video_info_of(older)
    assert older_info is not None and older_info.status == "pending"
    assert older_info.qualities == [] and not older_info.hls
    assert video_info_of(picture) is None


def test_hls_command_writes_only_relative_names() -> None:
    """Regression: the init segment follows the working directory, so the HLS step
    runs inside the rendition folder and names every output relative to it."""
    command = video_plan.hls_command("ffmpeg", Path("/abs/r480.mp4"))

    assert command[command.index("-hls_fmp4_init_filename") + 1] == "init.mp4"
    assert command[command.index("-hls_segment_filename") + 1] == "seg%05d.m4s"
    assert command[-1] == "index.m3u8"


def test_prune_keeps_only_the_current_version(tmp_path: Path) -> None:
    from src.media import transcode

    asset_id = uuid.uuid4()
    folder = transcode.video_dir(tmp_path, asset_id)
    (folder / "aaaaaaaaaaaa" / "hls").mkdir(parents=True)
    (folder / "bbbbbbbbbbbb").mkdir()
    (folder / ".cccccccccccc.part").mkdir()
    (folder / "r720.mp4").write_bytes(b"old layout")

    transcode.prune_versions(tmp_path, asset_id, "bbbbbbbbbbbb")

    assert [entry.name for entry in folder.iterdir()] == ["bbbbbbbbbbbb"]
    with pytest.raises(ValueError):
        transcode.version_dir(tmp_path, asset_id, "../escape")
