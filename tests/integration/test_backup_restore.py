"""Back up the .env database, then restore the file into a throwaway schema.

The restore never touches the public schema: it loads into a schema made for
the test and dropped afterwards.
"""

import uuid
import zipfile
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from psycopg import sql

from src.backup.archive import (
    TableEntry,
    read_manifest,
    schema_digest,
    verify_archive,
)
from src.backup.catalog import connect
from src.backup.dump import write_backup
from src.backup.load import check_restore, restore_backup
from src.config import get_settings
from src.reset import SCHEMA_FILE


@pytest.fixture
def connection() -> Iterator[psycopg.Connection]:
    with connect(get_settings().database_url) as conn:
        yield conn


@pytest.fixture
def scratch_schema(connection: psycopg.Connection) -> Iterator[str]:
    name = f"test_restore_{uuid.uuid4().hex[:12]}"
    yield name
    connection.rollback()
    connection.execute(
        sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(name))
    )
    connection.commit()


def sorted_rows(
    archive: zipfile.ZipFile, table: TableEntry, order: list[str]
) -> list[tuple[bytes, ...]]:
    """Rows of a COPY text file with their fields in `order`, sorted.

    Tabs and newlines inside values are escaped in COPY text format, so a raw
    split is exact. A database built over time may order columns differently
    from a fresh schema.sql, so rows are compared by column name.
    """
    index = [table.columns.index(column) for column in order]
    rows = [line.split(b"	") for line in archive.read(table.file).splitlines()]
    return sorted(tuple(row[i] for i in index) for row in rows)


def count_rows(connection: psycopg.Connection, schema: str, table: str) -> int:
    row = connection.execute(
        sql.SQL("SELECT count(*) FROM {}.{}").format(
            sql.Identifier(schema), sql.Identifier(table)
        )
    ).fetchone()
    assert row is not None
    return int(row[0])


def test_backup_lists_every_table_with_its_row_count(
    connection: psycopg.Connection, tmp_path: Path
) -> None:
    schema_sql = SCHEMA_FILE.read_text(encoding="utf-8")
    target = tmp_path / "backup.zip"
    manifest = write_backup(connection, target, "amigoact", schema_sql)

    assert target.exists()
    assert not (tmp_path / "backup.zip.part").exists()
    assert manifest.schema_sha256 == schema_digest(schema_sql)
    names = [table.name for table in manifest.tables]
    assert {"users", "organizations", "permissions"} <= set(names)
    for table in manifest.tables:
        assert table.rows == count_rows(connection, "public", table.name)
    with zipfile.ZipFile(target) as archive:
        assert read_manifest(archive) == manifest
        verify_archive(archive, manifest)


def test_restore_round_trip_gives_back_the_same_rows(
    connection: psycopg.Connection, scratch_schema: str, tmp_path: Path
) -> None:
    schema_sql = SCHEMA_FILE.read_text(encoding="utf-8")
    first = tmp_path / "first.zip"
    manifest = write_backup(connection, first, "amigoact", schema_sql)

    with zipfile.ZipFile(first) as archive:
        plan = check_restore(connection, manifest, schema_sql)
        assert plan.problems == []
        restore_backup(
            connection,
            archive,
            manifest,
            schema_sql,
            schema_digest(schema_sql),
            schema=scratch_schema,
        )

    second = tmp_path / "second.zip"
    again = write_backup(
        connection, second, "amigoact", schema_sql, schema=scratch_schema
    )
    assert [t.name for t in again.tables] == [t.name for t in manifest.tables]
    with zipfile.ZipFile(first) as one, zipfile.ZipFile(second) as two:
        for before, after in zip(manifest.tables, again.tables, strict=True):
            assert sorted(after.columns) == sorted(before.columns)
            assert after.rows == before.rows
            order = before.columns
            assert sorted_rows(one, before, order) == sorted_rows(two, after, order)


def test_restore_with_changed_schema_runs_seeds_again(
    connection: psycopg.Connection, scratch_schema: str, tmp_path: Path
) -> None:
    schema_sql = SCHEMA_FILE.read_text(encoding="utf-8")
    target = tmp_path / "backup.zip"
    manifest = write_backup(connection, target, "amigoact", schema_sql)
    permissions = count_rows(connection, "public", "permissions")

    with zipfile.ZipFile(target) as archive:
        restore_backup(
            connection, archive, manifest, schema_sql, "f" * 64, schema=scratch_schema
        )
    # Seeds use ON CONFLICT DO NOTHING, so running them again adds no duplicates.
    assert count_rows(connection, scratch_schema, "permissions") == permissions
