"""The backup file: a zip archive with a manifest and one COPY text file per table.

Layout of a backup file:

    manifest.json        format, version, source database, and every table
    data/<table>.tsv     the rows of one table in PostgreSQL COPY text format

The manifest lists each table with its columns, row count, and the SHA-256 of
its data file, so a damaged or edited file is refused before any data changes.
"""

import hashlib
import json
import re
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Annotated

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    StrictStr,
    StringConstraints,
    ValidationError,
    model_validator,
)

FORMAT = "amigoact-backup"
FORMAT_VERSION = 1
MANIFEST_NAME = "manifest.json"
DATA_DIR = "data"
CHUNK_SIZE = 1024 * 1024

# Table and column names as PostgreSQL stores unquoted identifiers.
Identifier = Annotated[str, StringConstraints(pattern=r"^[a-z_][a-z0-9_$]{0,62}$")]
Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class BackupError(Exception):
    """The backup file cannot be read or does not fit the target database."""


class TableEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: Identifier
    columns: list[Identifier] = Field(min_length=1)
    rows: StrictInt = Field(ge=0)
    file: StrictStr
    sha256: Sha256

    @model_validator(mode="after")
    def _check(self) -> TableEntry:
        if len(set(self.columns)) != len(self.columns):
            raise ValueError(f"table {self.name} lists a column twice")
        if self.file != data_file_name(self.name):
            raise ValueError(f"table {self.name} points at an unexpected file")
        return self


class Manifest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    format: StrictStr
    format_version: StrictInt
    created_at: datetime
    database: StrictStr
    server_version: StrictStr
    schema_sha256: Sha256
    tables: list[TableEntry]

    @model_validator(mode="after")
    def _check(self) -> Manifest:
        if self.format != FORMAT:
            raise ValueError("not an AmigoACT backup file")
        if self.format_version != FORMAT_VERSION:
            raise ValueError(
                f"backup format version {self.format_version} is not supported "
                f"(this code reads version {FORMAT_VERSION})"
            )
        names = [table.name for table in self.tables]
        if len(set(names)) != len(names):
            raise ValueError("a table is listed twice")
        return self

    @property
    def total_rows(self) -> int:
        return sum(table.rows for table in self.tables)


def data_file_name(table: str) -> str:
    return f"{DATA_DIR}/{table}.tsv"


def default_backup_name(database: str, moment: datetime) -> str:
    """File name like amigoact-20261203-142501Z.zip, safe on every file system."""
    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", database).strip("_") or "database"
    return f"{safe}-{moment.strftime('%Y%m%d-%H%M%SZ')}.zip"


def schema_digest(schema_sql: str) -> str:
    return hashlib.sha256(schema_sql.encode("utf-8")).hexdigest()


def parse_manifest(raw: bytes) -> Manifest:
    try:
        return Manifest.model_validate(json.loads(raw.decode("utf-8")))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise BackupError("manifest.json is not valid JSON") from error
    except ValidationError as error:
        first = error.errors()[0]
        where = ".".join(str(part) for part in first["loc"]) or "manifest"
        raise BackupError(f"manifest.json is invalid at {where}: {first['msg']}")


def manifest_bytes(manifest: Manifest) -> bytes:
    return manifest.model_dump_json(indent=2).encode("utf-8")


def read_manifest(archive: zipfile.ZipFile) -> Manifest:
    try:
        raw = archive.read(MANIFEST_NAME)
    except KeyError as error:
        raise BackupError("manifest.json is missing: not an AmigoACT backup") from error
    return parse_manifest(raw)


def open_archive(path: Path) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(path, "r")
    except FileNotFoundError as error:
        raise BackupError(f"file not found: {path}") from error
    except zipfile.BadZipFile as error:
        raise BackupError(f"not a zip file: {path}") from error


def verify_archive(archive: zipfile.ZipFile, manifest: Manifest) -> None:
    """Read every data file once and compare its checksum with the manifest."""
    names = set(archive.namelist())
    for table in manifest.tables:
        if table.file not in names:
            raise BackupError(f"{table.file} is missing from the backup")
        digest = hashlib.sha256()
        try:
            with archive.open(table.file) as source:
                while chunk := source.read(CHUNK_SIZE):
                    digest.update(chunk)
        except (zipfile.BadZipFile, OSError) as error:
            raise BackupError(f"{table.file} is damaged: {error}") from error
        if digest.hexdigest() != table.sha256:
            raise BackupError(f"{table.file} does not match its checksum")
