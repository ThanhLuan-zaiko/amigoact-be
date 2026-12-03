"""Load a backup file into the database, replacing everything in the schema.

The whole restore runs in one transaction: if any step fails, the database
keeps exactly the data it had before.
"""

import zipfile
from dataclasses import dataclass, field

from psycopg import Connection, Cursor, sql

from src.backup.archive import CHUNK_SIZE, BackupError, Manifest, TableEntry
from src.backup.catalog import (
    add_foreign_keys,
    drop_foreign_keys,
    foreign_keys,
    qualified,
    set_user_triggers,
    sync_sequences,
    table_columns,
)


@dataclass
class RestorePlan:
    """How the backup fits the tables that schema.sql creates."""

    problems: list[str] = field(default_factory=list)
    # Columns schema.sql has but the backup lacks; they get their defaults.
    filled_columns: dict[str, list[str]] = field(default_factory=dict)
    # Tables schema.sql has but the backup lacks; they keep only seed rows.
    missing_tables: list[str] = field(default_factory=list)


def plan_restore(manifest: Manifest, target: dict[str, list[str]]) -> RestorePlan:
    plan = RestorePlan()
    for table in manifest.tables:
        columns = target.get(table.name)
        if columns is None:
            plan.problems.append(f"table {table.name} does not exist in schema.sql")
            continue
        unknown = [column for column in table.columns if column not in columns]
        if unknown:
            plan.problems.append(
                f"table {table.name} has columns schema.sql lacks: {', '.join(unknown)}"
            )
        filled = [column for column in columns if column not in table.columns]
        if filled:
            plan.filled_columns[table.name] = filled
    listed = {table.name for table in manifest.tables}
    plan.missing_tables = sorted(name for name in target if name not in listed)
    return plan


def _recreate_schema(cursor: Cursor, schema: str, schema_sql: str) -> None:
    name = sql.Identifier(schema)
    cursor.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(name))
    cursor.execute(sql.SQL("CREATE SCHEMA {}").format(name))
    # A schema other than public still finds the extensions installed in public.
    path = [schema] if schema == "public" else [schema, "public"]
    cursor.execute(
        sql.SQL("SET LOCAL search_path TO {}").format(
            sql.SQL(", ").join(map(sql.Identifier, path))
        )
    )
    cursor.execute(schema_sql)


def _load_table(
    cursor: Cursor, archive: zipfile.ZipFile, schema: str, table: TableEntry
) -> None:
    statement = sql.SQL("COPY {} ({}) FROM STDIN").format(
        qualified(schema, table.name),
        sql.SQL(", ").join(map(sql.Identifier, table.columns)),
    )
    with cursor.copy(statement) as copy, archive.open(table.file) as source:
        while chunk := source.read(CHUNK_SIZE):
            copy.write(chunk)
    if cursor.rowcount >= 0 and cursor.rowcount != table.rows:
        raise BackupError(
            f"table {table.name}: loaded {cursor.rowcount} rows, "
            f"the manifest lists {table.rows}"
        )


CHECK_SCHEMA = "amigoact_restore_check"


def check_restore(
    connection: Connection, manifest: Manifest, schema_sql: str
) -> RestorePlan:
    """Load schema.sql into a scratch schema, compare it with the backup, roll back.

    Nothing is kept and the existing tables are not touched.
    """
    try:
        with connection.cursor() as cursor:
            _recreate_schema(cursor, CHECK_SCHEMA, schema_sql)
            return plan_restore(manifest, table_columns(cursor, CHECK_SCHEMA))
    finally:
        connection.rollback()


def restore_backup(
    connection: Connection,
    archive: zipfile.ZipFile,
    manifest: Manifest,
    schema_sql: str,
    schema_sha256: str,
    schema: str = "public",
) -> RestorePlan:
    """Drop `schema`, load schema.sql into it, then load every table of the backup.

    When schema.sql changed since the backup was made, it runs once more at the
    end, so seed rows added since then (for example new permissions) come back.
    Raises BackupError, or a database error, after rolling everything back.
    """
    names = [table.name for table in manifest.tables]
    connection.execute("SET client_encoding TO 'UTF8'")
    connection.commit()
    with connection.transaction(), connection.cursor() as cursor:
        _recreate_schema(cursor, schema, schema_sql)
        plan = plan_restore(manifest, table_columns(cursor, schema))
        if plan.problems:
            raise BackupError("; ".join(plan.problems))
        keys = foreign_keys(cursor, schema)
        drop_foreign_keys(cursor, schema, keys)
        set_user_triggers(cursor, schema, names, enabled=False)
        if names:
            cursor.execute(
                sql.SQL("TRUNCATE {}").format(
                    sql.SQL(", ").join(qualified(schema, name) for name in names)
                )
            )
        for table in manifest.tables:
            _load_table(cursor, archive, schema, table)
        set_user_triggers(cursor, schema, names, enabled=True)
        add_foreign_keys(cursor, schema, keys)
        sync_sequences(cursor, schema)
        if manifest.schema_sha256 != schema_sha256:
            cursor.execute(schema_sql)
    return plan
