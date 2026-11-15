"""Running ffprobe and ffmpeg on a stored video, and where the results live.

Layout, where <version> is a fresh 12-hex name for each run:
  <media_root>/video/<asset_id>/<version>/r480.mp4, r720.mp4, ...
  <media_root>/video/<asset_id>/<version>/hls/master.m3u8
  <media_root>/video/<asset_id>/<version>/hls/r720/index.m3u8, init.mp4, seg00000.m4s

Each run builds in a temporary folder and renames it to a new version name, which
never exists yet, so a reader never sees half a set and nothing is overwritten. That
matters on Windows, where a file being streamed cannot be deleted or replaced. The
asset records which version is current; older ones are removed when they can be. The poster frame comes back as
bytes; the caller stores it as picture variants like any upload.
"""

import re
import shutil
import subprocess
import uuid
from dataclasses import dataclass
from pathlib import Path

from src.media import video_plan
from src.media.video_plan import Probe, Rendition

VIDEO_DIR = "video"
HLS_DIR = "hls"
MP4_MIME = "video/mp4"
PLAYLIST_MIME = "application/vnd.apple.mpegurl"
SEGMENT_MIME = "video/iso.segment"
VERSION = re.compile(r"[0-9a-f]{12}")


class TranscodeFailed(RuntimeError):
    """ffmpeg exited with an error, ran out of time, or is not installed."""


@dataclass(frozen=True)
class Tools:
    ffmpeg: str
    ffprobe: str
    timeout: int


@dataclass(frozen=True)
class Result:
    probe: Probe
    renditions: list[Rendition]
    hls: bool
    poster: bytes
    version: str


def video_dir(root: Path, asset_id: uuid.UUID) -> Path:
    return root / VIDEO_DIR / str(asset_id)


def version_dir(root: Path, asset_id: uuid.UUID, version: str) -> Path:
    if VERSION.fullmatch(version) is None:
        raise ValueError("invalid video version")
    return video_dir(root, asset_id) / version


def rendition_path(root: Path, asset_id: uuid.UUID, version: str, tier: int) -> Path:
    return version_dir(root, asset_id, version) / f"r{int(tier)}.mp4"


def hls_dir(root: Path, asset_id: uuid.UUID, version: str) -> Path:
    return version_dir(root, asset_id, version) / HLS_DIR


def prune_versions(root: Path, asset_id: uuid.UUID, keep: str) -> None:
    """Remove older versions and leftovers. Files still being streamed stay for now."""
    folder = video_dir(root, asset_id)
    if not folder.is_dir():
        return
    for entry in folder.iterdir():
        if entry.name == keep:
            continue
        if entry.is_dir():
            shutil.rmtree(entry, ignore_errors=True)
        else:
            try:
                entry.unlink()
            except OSError:
                pass  # still open; the next run or the cleanup removes it


def remove_video(root: Path, asset_id: uuid.UUID) -> None:
    shutil.rmtree(video_dir(root, asset_id), ignore_errors=True)


def available(tools: Tools) -> bool:
    return all(shutil.which(name) for name in (tools.ffmpeg, tools.ffprobe))


def _run(command: list[str], timeout: int, cwd: Path | None = None) -> str:
    try:
        done = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            cwd=cwd,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise TranscodeFailed(str(error)) from error
    if done.returncode != 0:
        raise TranscodeFailed(done.stderr.strip()[-500:] or "ffmpeg failed")
    return done.stdout


def probe(tools: Tools, source: Path, mime: str) -> Probe:
    command = video_plan.probe_command(tools.ffprobe, source, mime)
    return video_plan.parse_probe(_run(command, tools.timeout))


def _build(tools: Tools, source: Path, mime: str, work: Path, found: Probe) -> Result:
    renditions = video_plan.renditions_for(found)
    for rendition in renditions:
        target = work / f"{rendition.name}.mp4"
        _run(
            video_plan.transcode_command(
                tools.ffmpeg, source, mime, target, rendition, found
            ),
            tools.timeout,
        )
    hls = video_plan.wants_hls(found)
    if hls:
        for rendition in renditions:
            folder = work / HLS_DIR / rendition.name
            folder.mkdir(parents=True)
            _run(
                video_plan.hls_command(
                    tools.ffmpeg, (work / f"{rendition.name}.mp4").resolve()
                ),
                tools.timeout,
                cwd=folder,
            )
        # Bytes, not text: text mode on Windows would write CRLF line endings.
        (work / HLS_DIR / "master.m3u8").write_bytes(
            video_plan.master_playlist(renditions).encode("ascii")
        )
    poster = work / "poster.jpg"
    _run(
        video_plan.poster_command(tools.ffmpeg, source, mime, poster, found),
        tools.timeout,
    )
    data = poster.read_bytes()
    poster.unlink()
    return Result(found, renditions, hls, data, "")


def transcode(
    tools: Tools, root: Path, asset_id: uuid.UUID, source: Path, mime: str
) -> Result:
    """Probe, encode every copy, cut HLS, take a poster, then rename into a new version.

    The caller records result.version on the asset and then prunes older versions.
    """
    found = probe(tools, source, mime)
    version = uuid.uuid4().hex[:12]
    final = version_dir(root, asset_id, version)
    work = final.parent / f".{version}.part"
    work.mkdir(parents=True)
    try:
        built = _build(tools, source, mime, work, found)
        work.rename(final)
    except OSError as error:
        raise TranscodeFailed(str(error)) from error
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return Result(built.probe, built.renditions, built.hls, built.poster, version)
