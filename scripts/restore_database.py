"""Restore a backup file made by scripts/backup_database.py into the database in .env.

Without --apply this script only checks the file and the target and changes
nothing. With --apply it creates the database if the server does not have it,
then replaces ALL data in it with the backup, in one transaction.
"""

import argparse
import sys
from pathlib import Path

import psycopg
from sqlalchemy import make_url

from src.backup.archive import (
    BackupError,
    Manifest,
    open_archive,
    read_manifest,
    schema_digest,
    verify_archive,
)
from src.backup.catalog import connect, table_columns
from src.backup.load import RestorePlan, check_restore, restore_backup
from src.config import get_settings
from src.reset import SCHEMA_FILE, create_database, database_exists, database_name


def describe(manifest: Manifest, schema_sha256: str) -> None:
    print(f"Backup of '{manifest.database}' made {manifest.created_at.isoformat()}")
    print(f"  PostgreSQL {manifest.server_version}")
    print(f"  Tables: {len(manifest.tables)}, rows: {manifest.total_rows}")
    if manifest.schema_sha256 != schema_sha256:
        print(
            "  schema.sql changed since this backup. Columns added since then get "
            "their defaults, and schema.sql runs again after the data to add new seed rows."
        )


def report(plan: RestorePlan) -> bool:
    for table, columns in plan.filled_columns.items():
        print(f"  {table}: new columns take their defaults: {', '.join(columns)}")
    for table in plan.missing_tables:
        print(f"  {table}: not in the backup, keeps only rows schema.sql seeds")
    for problem in plan.problems:
        print(f"  Problem: {problem}")
    return not plan.problems


def confirm(name: str) -> bool:
    typed = input(
        f"This replaces ALL data in '{name}' with the backup. "
        "Type the database name to confirm: "
    )
    if typed.strip() == name:
        return True
    print("Confirmation did not match. Nothing was changed.")
    return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path, help="backup .zip file to restore")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="create the database if missing and replace all its data with the backup",
    )
    args = parser.parse_args()

    database_url = get_settings().database_url
    schema_sql = SCHEMA_FILE.read_text(encoding="utf-8")
    schema_sha256 = schema_digest(schema_sql)
    try:
        name = database_name(database_url)
        archive = open_archive(args.file)
    except (ValueError, BackupError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    with archive:
        try:
            manifest = read_manifest(archive)
            verify_archive(archive, manifest)
        except BackupError as error:
            print(f"Error: {error}. Nothing was changed.", file=sys.stderr)
            return 1
        describe(manifest, schema_sha256)
        print("  Checksums: OK")

        url = make_url(database_url)
        print(f"Target: {url.host}:{url.port}/{name} as user '{url.username}'")
        exists = database_exists(database_url)
        if exists:
            with connect(database_url) as connection:
                with connection.cursor() as cursor:
                    current = table_columns(cursor, "public")
                connection.rollback()
                print(f"Tables in public schema now: {len(current)}")
                if not report(check_restore(connection, manifest, schema_sql)):
                    print("The backup does not fit schema.sql. Nothing was changed.")
                    return 1
        else:
            print(f"Database '{name}' does not exist on the server yet.")

        if not args.apply:
            print("Dry run: nothing was changed. Run with --apply to restore.")
            return 0
        if not confirm(name):
            return 1
        if not exists:
            create_database(database_url)
            print(f"Created database '{name}'.")
        try:
            with connect(database_url) as connection:
                restore_backup(connection, archive, manifest, schema_sql, schema_sha256)
        except (BackupError, psycopg.Error) as error:
            print(f"Error: {error}. Nothing was changed.", file=sys.stderr)
            return 1

    print(
        f"Restore complete: '{name}' now holds {manifest.total_rows} rows from the backup."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
