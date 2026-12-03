"""Back up the database named in .env into one portable .zip file.

The file holds every table of the public schema in PostgreSQL COPY text format,
plus a manifest with row counts and checksums. Restore it on any machine with
scripts/restore_database.py. This script only reads the database.
"""

import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import make_url

from src.backup.archive import default_backup_name
from src.backup.catalog import connect
from src.backup.dump import write_backup
from src.config import get_settings
from src.reset import SCHEMA_FILE, database_name

DEFAULT_DIR = Path("backups")


def output_path(requested: Path | None, database: str, moment: datetime) -> Path:
    name = default_backup_name(database, moment)
    if requested is None:
        return DEFAULT_DIR / name
    if requested.is_dir():
        return requested / name
    return requested if requested.suffix else requested.with_suffix(".zip")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        help=f"file or folder to write to; default is {DEFAULT_DIR}/<name>-<time>.zip",
    )
    args = parser.parse_args()

    database_url = get_settings().database_url
    try:
        name = database_name(database_url)
    except ValueError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    url = make_url(database_url)
    target = output_path(args.output, name, datetime.now(UTC))
    if target.exists():
        print(
            f"Error: {target} already exists. Choose another --output.", file=sys.stderr
        )
        return 1

    print(f"Source: {url.host}:{url.port}/{name} as user '{url.username}'")
    schema_sql = SCHEMA_FILE.read_text(encoding="utf-8")
    with connect(database_url) as connection:
        manifest = write_backup(connection, target, name, schema_sql)

    size_mb = target.stat().st_size / (1024 * 1024)
    print(f"Tables: {len(manifest.tables)}, rows: {manifest.total_rows}")
    print(f"Backup written: {target.resolve()} ({size_mb:.2f} MB)")
    print(
        "The file holds personal data and password hashes: keep it private. "
        "Uploaded files (MEDIA_DIR) and keys in .env are not included."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
