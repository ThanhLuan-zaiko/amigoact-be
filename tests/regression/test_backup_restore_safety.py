"""A restore that cannot finish must leave the database exactly as it was."""

import hashlib
import io
import uuid
import zipfile
from collections.abc import Iterator
from datetime import UTC, datetime

import psycopg
import pytest
from psycopg import sql

from src.backup.archive import (
    FORMAT,
    FORMAT_VERSION,
    BackupError,
    Manifest,
    TableEntry,
    data_file_name,
)
from src.backup.catalog import connect
from src.backup.load import check_restore, restore_backup
from src.config import get_settings
from src.reset import SCHEMA_FILE


@pytest.fixture
def connection() -> Iterator[psycopg.Connection]:
    with connect(get_settings().database_url) as conn:
        yield conn


@pytest.fixture
def marked_schema(connection: psycopg.Connection) -> Iterator[str]:
    """A throwaway schema holding one marker row that a failed restore must keep."""
    name = sql.Identifier(f"test_restore_{uuid.uuid4().hex[:12]}")
    connection.execute(sql.SQL("CREATE SCHEMA {}").format(name))
    connection.execute(sql.SQL("CREATE TABLE {}.marker (v text)").format(name))
    connection.execute(sql.SQL("INSERT INTO {}.marker VALUES ('kept')").format(name))
    connection.commit()
    yield name.as_string(connection).strip('"')
    connection.rollback()
    connection.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(name))
    connection.commit()


def one_table_backup(
    table: str, columns: list[str], data: bytes, rows: int
) -> tuple[Manifest, zipfile.ZipFile]:
    entry = TableEntry(
        name=table,
        columns=columns,
        rows=rows,
        file=data_file_name(table),
        sha256=hashlib.sha256(data).hexdigest(),
    )
    manifest = Manifest(
        format=FORMAT,
        format_version=FORMAT_VERSION,
        created_at=datetime.now(UTC),
        database="amigoact",
        server_version="17",
        schema_sha256="0" * 64,
        tables=[entry],
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(entry.file, data)
    return manifest, zipfile.ZipFile(io.BytesIO(buffer.getvalue()))


def marker(connection: psycopg.Connection, schema: str) -> list[tuple[str]]:
    query = sql.SQL("SELECT v FROM {}.marker").format(sql.Identifier(schema))
    rows = connection.execute(query).fetchall()
    connection.rollback()
    return rows


def test_unknown_column_is_refused_and_nothing_changes(
    connection: psycopg.Connection, marked_schema: str
) -> None:
    schema_sql = SCHEMA_FILE.read_text(encoding="utf-8")
    manifest, archive = one_table_backup("org_types", ["code", "gone"], b"", 0)

    assert check_restore(connection, manifest, schema_sql).problems == [
        "table org_types has columns schema.sql lacks: gone"
    ]
    with pytest.raises(BackupError, match="gone"):
        restore_backup(
            connection, archive, manifest, schema_sql, "0" * 64, schema=marked_schema
        )
    assert marker(connection, marked_schema) == [("kept",)]


def test_row_count_mismatch_rolls_back(
    connection: psycopg.Connection, marked_schema: str
) -> None:
    schema_sql = SCHEMA_FILE.read_text(encoding="utf-8")
    data = b"zz_test\tTest\t99\n"
    manifest, archive = one_table_backup(
        "org_types", ["code", "name", "sort_order"], data, 5
    )
    with pytest.raises(BackupError, match="loaded 1 rows"):
        restore_backup(
            connection, archive, manifest, schema_sql, "0" * 64, schema=marked_schema
        )
    assert marker(connection, marked_schema) == [("kept",)]


def test_broken_foreign_key_rolls_back(
    connection: psycopg.Connection, marked_schema: str
) -> None:
    schema_sql = SCHEMA_FILE.read_text(encoding="utf-8")
    # A role permission pointing at a permission code that does not exist.
    data = f"{uuid.uuid4()}\tno.such_permission\n".encode()
    manifest, archive = one_table_backup(
        "role_permissions", ["role_id", "permission_code"], data, 1
    )
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        restore_backup(
            connection, archive, manifest, schema_sql, "0" * 64, schema=marked_schema
        )
    assert marker(connection, marked_schema) == [("kept",)]
