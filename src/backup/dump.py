"""Write every table of the database into one backup file."""

import hashlib
import os
import zipfile
from datetime import UTC, datetime
from pathlib import Path

from psycopg import Connection, Cursor, sql

from src.backup.archive import (
    FORMAT,
    FORMAT_VERSION,
    MANIFEST_NAME,
    Manifest,
    TableEntry,
    data_file_name,
    manifest_bytes,
    schema_digest,
)
from src.backup.catalog import qualified, table_columns


def _copy_table(
    cursor: Cursor,
    archive: zipfile.ZipFile,
    schema: str,
    table: str,
    columns: list[str],
) -> TableEntry:
    statement = sql.SQL("COPY {} ({}) TO STDOUT").format(
        qualified(schema, table), sql.SQL(", ").join(map(sql.Identifier, columns))
    )
    digest = hashlib.sha256()
    rows = 0
    name = data_file_name(table)
    with (
        archive.open(name, "w", force_zip64=True) as target,
        cursor.copy(statement) as copy,
    ):
        for chunk in copy:
            data = bytes(chunk)
            digest.update(data)
            # COPY text format escapes newlines inside values, so each
            # line break ends exactly one row.
            rows += data.count(b"\n")
            target.write(data)
    return TableEntry(
        name=table, columns=columns, rows=rows, file=name, sha256=digest.hexdigest()
    )


def write_backup(
    connection: Connection,
    output: Path,
    database: str,
    schema_sql: str,
    schema: str = "public",
) -> Manifest:
    """Copy every table of `schema` into `output` from one consistent snapshot.

    The file is written next to `output` first and renamed at the end, so an
    interrupted run never leaves a half-written backup under the final name.
    """
    partial = output.with_name(output.name + ".part")
    output.parent.mkdir(parents=True, exist_ok=True)
    connection.execute("SET client_encoding TO 'UTF8'")
    connection.commit()
    try:
        with connection.transaction(), connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            version = cursor.execute("SHOW server_version").fetchone()
            tables = table_columns(cursor, schema)
            with zipfile.ZipFile(
                partial, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
            ) as archive:
                entries = [
                    _copy_table(cursor, archive, schema, table, columns)
                    for table, columns in tables.items()
                ]
                manifest = Manifest(
                    format=FORMAT,
                    format_version=FORMAT_VERSION,
                    created_at=datetime.now(UTC),
                    database=database,
                    server_version=str(version[0]) if version else "",
                    schema_sha256=schema_digest(schema_sql),
                    tables=entries,
                )
                archive.writestr(MANIFEST_NAME, manifest_bytes(manifest))
        os.replace(partial, output)
    finally:
        partial.unlink(missing_ok=True)
    return manifest
