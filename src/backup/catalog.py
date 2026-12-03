"""Read tables, columns, foreign keys, and sequences of one schema from the catalog."""

from dataclasses import dataclass

import psycopg
from psycopg import Cursor, sql
from sqlalchemy import make_url

TABLE_COLUMNS_SQL = """
SELECT c.relname, a.attname
  FROM pg_class c
  JOIN pg_namespace n ON n.oid = c.relnamespace
  JOIN pg_attribute a ON a.attrelid = c.oid
 WHERE n.nspname = %s
   AND c.relkind IN ('r', 'p')
   AND a.attnum > 0
   AND NOT a.attisdropped
   AND a.attgenerated = ''
 ORDER BY c.relname, a.attnum
"""

FOREIGN_KEYS_SQL = """
SELECT c.relname, k.conname, pg_get_constraintdef(k.oid)
  FROM pg_constraint k
  JOIN pg_class c ON c.oid = k.conrelid
  JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE n.nspname = %s AND k.contype = 'f'
 ORDER BY c.relname, k.conname
"""

OWNED_SEQUENCES_SQL = """
SELECT t.relname, a.attname, s.relname
  FROM pg_class s
  JOIN pg_namespace n ON n.oid = s.relnamespace
  JOIN pg_depend d ON d.objid = s.oid AND d.deptype IN ('a', 'i')
  JOIN pg_class t ON t.oid = d.refobjid
  JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = d.refobjsubid
 WHERE s.relkind = 'S' AND n.nspname = %s
 ORDER BY t.relname, a.attname
"""


@dataclass(frozen=True)
class ForeignKey:
    table: str
    name: str
    definition: str


def connect(database_url: str) -> psycopg.Connection:
    """Open a plain psycopg connection from the SQLAlchemy URL in .env."""
    url = make_url(database_url).set(drivername="postgresql")
    return psycopg.connect(url.render_as_string(hide_password=False))


def table_columns(cursor: Cursor, schema: str) -> dict[str, list[str]]:
    """Every table of the schema with its columns in table order."""
    columns: dict[str, list[str]] = {}
    for table, column in cursor.execute(TABLE_COLUMNS_SQL, (schema,)).fetchall():
        columns.setdefault(table, []).append(column)
    return columns


def foreign_keys(cursor: Cursor, schema: str) -> list[ForeignKey]:
    rows = cursor.execute(FOREIGN_KEYS_SQL, (schema,)).fetchall()
    return [ForeignKey(table, name, definition) for table, name, definition in rows]


def qualified(schema: str, table: str) -> sql.Composed:
    return sql.SQL("{}.{}").format(sql.Identifier(schema), sql.Identifier(table))


def drop_foreign_keys(cursor: Cursor, schema: str, keys: list[ForeignKey]) -> None:
    for key in keys:
        cursor.execute(
            sql.SQL("ALTER TABLE {} DROP CONSTRAINT {}").format(
                qualified(schema, key.table), sql.Identifier(key.name)
            )
        )


def add_foreign_keys(cursor: Cursor, schema: str, keys: list[ForeignKey]) -> None:
    """Put the keys back. Each one checks every row, so broken links fail here."""
    for key in keys:
        cursor.execute(
            sql.SQL("ALTER TABLE {} ADD CONSTRAINT {} {}").format(
                qualified(schema, key.table),
                sql.Identifier(key.name),
                sql.SQL(key.definition),
            )
        )


def set_user_triggers(
    cursor: Cursor, schema: str, tables: list[str], enabled: bool
) -> None:
    """Turn the schema's own triggers off while rows load, and on again after."""
    action = sql.SQL("ENABLE" if enabled else "DISABLE")
    for table in tables:
        cursor.execute(
            sql.SQL("ALTER TABLE {} {} TRIGGER USER").format(
                qualified(schema, table), action
            )
        )


def sync_sequences(cursor: Cursor, schema: str) -> None:
    """Move serial and identity sequences past the highest restored value."""
    for table, column, sequence in cursor.execute(
        OWNED_SEQUENCES_SQL, (schema,)
    ).fetchall():
        cursor.execute(
            sql.SQL(
                "SELECT setval({seq}::regclass, "
                "COALESCE((SELECT max({col}) FROM {tbl}), 1), "
                "(SELECT max({col}) IS NOT NULL FROM {tbl}))"
            ).format(
                seq=sql.Literal(f'"{schema}"."{sequence}"'),
                col=sql.Identifier(column),
                tbl=qualified(schema, table),
            )
        )
