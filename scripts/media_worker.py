"""Transcode uploaded videos in a process of its own.

Use this instead of VIDEO_WORKER=true when the API runs several workers, or when
transcoding should not share CPU with requests. Several copies may run at once:
each claims a different video. Stop it with Ctrl+C. With --once it handles the
videos waiting now and exits.
"""

import argparse
import logging
import threading

from sqlalchemy.orm import Session

from src.config import get_settings
from src.database import create_database_engine
from src.media import transcode, video_jobs
from src.media.storage import get_media_root
from src.media.video_worker import configured_tools, drain, stale_after


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--once", action="store_true", help="handle the waiting videos, then exit"
    )
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    tools = configured_tools()
    if not transcode.available(tools):
        print("ffmpeg or ffprobe was not found. Set FFMPEG_PATH and FFPROBE_PATH.")
        return 1
    engine = create_database_engine(get_settings().database_url)
    try:
        if args.once:
            with Session(engine) as db:
                while video_jobs.process_one(
                    db, get_media_root(), tools, stale_after(tools)
                ):
                    pass
            return 0
        stop = threading.Event()
        try:
            drain(engine, stop)
        except KeyboardInterrupt:
            stop.set()
        return 0
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
