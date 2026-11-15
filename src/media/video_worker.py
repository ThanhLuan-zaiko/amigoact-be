"""The loop that drains the video queue, in a thread of the API or in its own process."""

import logging
import threading

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from src.config import get_media_settings
from src.media import transcode, video_jobs
from src.media.transcode import Tools

logger = logging.getLogger(__name__)

POLL_SECONDS = 3.0


def configured_tools() -> Tools:
    settings = get_media_settings()
    return Tools(
        settings.ffmpeg_path, settings.ffprobe_path, settings.video_timeout_seconds
    )


def stale_after(tools: Tools) -> float:
    """A job still processing after every step could have timed out has lost its worker."""
    return float(tools.timeout * 8)


def drain(engine: Engine, stop: threading.Event) -> None:
    root = get_media_settings().media_dir
    tools = configured_tools()
    while not stop.is_set():
        try:
            with Session(engine) as db:
                ran = video_jobs.process_one(db, root, tools, stale_after(tools))
        except Exception:
            logger.exception("Video worker step failed")
            ran = False
        if not ran:
            stop.wait(POLL_SECONDS)


class VideoWorker:
    def __init__(self, engine: Engine) -> None:
        self._stop = threading.Event()
        self._thread = threading.Thread(
            target=drain, args=(engine, self._stop), name="video-worker", daemon=True
        )

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)


def start_inline(engine: Engine) -> VideoWorker | None:
    """Start the in-process worker when VIDEO_WORKER is on and ffmpeg is installed."""
    if not get_media_settings().video_worker:
        return None
    if not transcode.available(configured_tools()):
        logger.warning("VIDEO_WORKER is on, but ffmpeg or ffprobe was not found")
        return None
    worker = VideoWorker(engine)
    worker.start()
    logger.info("Video worker started")
    return worker
