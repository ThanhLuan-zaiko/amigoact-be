"""What to make from an uploaded video, and the ffmpeg commands that make it.

Pure functions: no subprocess, no disk, no database, so they are unit tested.
transcode.py runs the commands this module builds.

Every upload becomes H.264/AAC MP4 copies at up to three heights (480p, 720p,
1080p), never taller than the source. The tier applies to the short side, so a
portrait phone video at 720p is 720 px wide. Videos long enough also get HLS: the
same MP4 copies cut into four-second fMP4 segments, so a player can drop to a
smaller copy on a weak connection. A poster frame is taken for the still picture.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Short-side height and the bitrate cap for each copy.
TIERS = (480, 720, 1080)
VIDEO_KBPS = {480: 1200, 720: 2800, 1080: 5000}
AUDIO_KBPS = 128
SEGMENT_SECONDS = 4
# Shorter videos play as one MP4; adaptive streaming only pays off on longer ones.
HLS_MIN_SECONDS = 20.0
MAX_SECONDS = 15 * 60
MAX_SIDE = 4096
POSTER_SECONDS = 1.0
# Demuxer per stored type, so ffmpeg never guesses the format from the content.
DEMUXER = {"video/mp4": "mov", "video/webm": "matroska"}
QUIET = ["-hide_banner", "-loglevel", "error"]
# ffprobe never reads stdin and has no -nostdin option; ffmpeg needs it.
SAFE_INPUT = ["-nostdin", *QUIET]
PROTOCOLS = ["-protocol_whitelist", "file"]


class VideoRejected(ValueError):
    """ffprobe found no usable video stream, or the video is too long or too large."""


@dataclass(frozen=True)
class Probe:
    # Display size: already turned for a rotated phone video.
    width: int
    height: int
    duration: float
    has_audio: bool


@dataclass(frozen=True)
class Rendition:
    tier: int
    width: int
    height: int

    @property
    def name(self) -> str:
        return f"r{self.tier}"

    @property
    def bandwidth(self) -> int:
        """Peak bits per second for the HLS master playlist."""
        return (VIDEO_KBPS[self.tier] + AUDIO_KBPS) * 1000


def even(value: float) -> int:
    """H.264 with 4:2:0 colour needs even sides."""
    return max(2, round(value / 2) * 2)


def _rotation(stream: dict[str, Any]) -> int:
    for item in stream.get("side_data_list") or []:
        if isinstance(item, dict) and "rotation" in item:
            return int(float(item["rotation"]))
    tags = stream.get("tags")
    if isinstance(tags, dict) and "rotate" in tags:
        return int(float(tags["rotate"]))
    return 0


def parse_probe(raw: str) -> Probe:
    """Read `ffprobe -print_format json -show_streams -show_format` output."""
    try:
        data = json.loads(raw)
        streams = data.get("streams") or []
        video = next(s for s in streams if s.get("codec_type") == "video")
        width, height = int(video["width"]), int(video["height"])
        duration = float(video.get("duration") or data["format"]["duration"])
    except (ValueError, KeyError, TypeError, StopIteration, AttributeError) as error:
        raise VideoRejected("no usable video stream") from error
    if _rotation(video) % 180 != 0:
        width, height = height, width
    if width <= 0 or height <= 0 or duration <= 0:
        raise VideoRejected("empty video")
    if duration > MAX_SECONDS or max(width, height) > MAX_SIDE:
        raise VideoRejected("video too long or too large")
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    return Probe(width, height, duration, has_audio)


def renditions_for(probe: Probe) -> list[Rendition]:
    """Each tier the source can fill; a source below 480p keeps its own size."""
    short = min(probe.width, probe.height)
    tiers = [tier for tier in TIERS if tier <= short] or [TIERS[0]]
    result = []
    for tier in tiers:
        target = min(tier, even(short))
        scale = target / short
        result.append(
            Rendition(tier, even(probe.width * scale), even(probe.height * scale))
        )
    return result


def wants_hls(probe: Probe) -> bool:
    return probe.duration >= HLS_MIN_SECONDS


def probe_command(ffprobe: str, source: Path, mime: str) -> list[str]:
    return [
        ffprobe,
        *QUIET,
        *PROTOCOLS,
        "-f",
        DEMUXER[mime],
        "-print_format",
        "json",
        "-show_streams",
        "-show_format",
        str(source),
    ]


def transcode_command(
    ffmpeg: str,
    source: Path,
    mime: str,
    target: Path,
    rendition: Rendition,
    probe: Probe,
) -> list[str]:
    kbps = VIDEO_KBPS[rendition.tier]
    audio = (
        ["-c:a", "aac", "-b:a", f"{AUDIO_KBPS}k", "-ac", "2"]
        if probe.has_audio
        else ["-an"]
    )
    return [
        ffmpeg,
        *SAFE_INPUT,
        "-y",
        *PROTOCOLS,
        "-f",
        DEMUXER[mime],
        "-i",
        str(source),
        "-map",
        "0:v:0",
        *(["-map", "0:a:0"] if probe.has_audio else []),
        "-vf",
        f"scale={rendition.width}:{rendition.height}",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "23",
        "-maxrate",
        f"{kbps}k",
        "-bufsize",
        f"{kbps * 2}k",
        "-pix_fmt",
        "yuv420p",
        # A key frame every segment length, so HLS can cut without re-encoding.
        "-force_key_frames",
        f"expr:gte(t,n_forced*{SEGMENT_SECONDS})",
        *audio,
        "-map_metadata",
        "-1",
        "-movflags",
        "+faststart",
        str(target),
    ]


def poster_command(
    ffmpeg: str, source: Path, mime: str, target: Path, probe: Probe
) -> list[str]:
    at = min(POSTER_SECONDS, probe.duration / 10)
    return [
        ffmpeg,
        *SAFE_INPUT,
        "-y",
        *PROTOCOLS,
        "-ss",
        f"{at:.2f}",
        "-f",
        DEMUXER[mime],
        "-i",
        str(source),
        "-frames:v",
        "1",
        "-q:v",
        "2",
        str(target),
    ]


def hls_command(ffmpeg: str, source: Path) -> list[str]:
    """Cut one finished MP4 copy into fMP4 segments without re-encoding.

    Run it inside the rendition folder: ffmpeg writes the init segment relative to
    its working directory, not to the playlist, so every output name is relative.
    """
    return [
        ffmpeg,
        *SAFE_INPUT,
        "-y",
        *PROTOCOLS,
        "-f",
        "mov",
        "-i",
        str(source),
        "-c",
        "copy",
        "-f",
        "hls",
        "-hls_time",
        str(SEGMENT_SECONDS),
        "-hls_playlist_type",
        "vod",
        "-hls_segment_type",
        "fmp4",
        "-hls_fmp4_init_filename",
        "init.mp4",
        "-hls_segment_filename",
        "seg%05d.m4s",
        "index.m3u8",
    ]


def master_playlist(renditions: list[Rendition]) -> str:
    lines = ["#EXTM3U", "#EXT-X-VERSION:7", "#EXT-X-INDEPENDENT-SEGMENTS"]
    for rendition in renditions:
        lines.append(
            f"#EXT-X-STREAM-INF:BANDWIDTH={rendition.bandwidth},"
            f"RESOLUTION={rendition.width}x{rendition.height}"
        )
        lines.append(f"{rendition.name}/index.m3u8")
    return "\n".join(lines) + "\n"
