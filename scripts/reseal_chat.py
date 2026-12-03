"""Move chat messages sealed with a key from CHAT_ENCRYPTION_OLD_KEYS to CHAT_ENCRYPTION_KEY.

Without --apply this script only reports what it would rewrite and changes nothing.
Messages that no configured key opens are never changed, only counted.
"""

import argparse

from sqlalchemy.orm import Session

from src.chat.reseal import reseal_all
from src.config import get_chat_settings, get_settings
from src.database import create_database_engine


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="rewrite the texts that an old key opens with the current key",
    )
    args = parser.parse_args()

    old_keys = len(get_chat_settings().old_keys)
    engine = create_database_engine(get_settings().database_url)
    with Session(engine) as db:
        report = reseal_all(db, apply=args.apply)

    mode = "applied" if args.apply else "dry run, nothing changed"
    print(f"Chat reseal ({mode}), old keys configured: {old_keys}")
    print(f"  texts already on the current key: {report.current}")
    print(f"  texts moved to the current key:   {report.resealed}")
    print(f"  texts no key opens (kept as is):  {len(report.unreadable)}")
    print(f"  broken texts (kept as is):        {len(report.broken)}")
    if report.unreadable and not old_keys:
        print("  add the key they were written with to CHAT_ENCRYPTION_OLD_KEYS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
