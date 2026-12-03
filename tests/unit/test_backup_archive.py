import hashlib
import io
import json
import zipfile
from datetime import UTC, datetime
from typing import Any

import pytest

from src.backup.archive import (
    FORMAT,
    FORMAT_VERSION,
    MANIFEST_NAME,
    BackupError,
    data_file_name,
    default_backup_name,
    parse_manifest,
    read_manifest,
    verify_archive,
)
from src.backup.load import plan_restore

DATA = b"1\tAn\n2\tBinh\n"


def manifest_dict(**changes: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "format": FORMAT,
        "format_version": FORMAT_VERSION,
        "created_at": "2026-12-03T08:00:00+00:00",
        "database": "amigoact",
        "server_version": "17.2",
        "schema_sha256": "0" * 64,
        "tables": [
            {
                "name": "users",
                "columns": ["id", "full_name"],
                "rows": 2,
                "file": data_file_name("users"),
                "sha256": hashlib.sha256(DATA).hexdigest(),
            }
        ],
    }
    body.update(changes)
    return body


def table_with(**changes: Any) -> dict[str, Any]:
    table = dict(manifest_dict()["tables"][0])
    table.update(changes)
    return table


def as_bytes(body: dict[str, Any]) -> bytes:
    return json.dumps(body).encode("utf-8")


def archive_with(files: dict[str, bytes]) -> zipfile.ZipFile:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return zipfile.ZipFile(io.BytesIO(buffer.getvalue()))


def test_default_name_has_database_and_utc_time() -> None:
    moment = datetime(2026, 12, 3, 14, 25, 1, tzinfo=UTC)
    assert default_backup_name("amigoact", moment) == "amigoact-20261203-142501Z.zip"


def test_default_name_replaces_unsafe_characters() -> None:
    moment = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    assert default_backup_name("my db/../x", moment) == "my_db_x-20260102-030405Z.zip"


def test_valid_manifest_is_read() -> None:
    manifest = parse_manifest(as_bytes(manifest_dict()))
    assert manifest.tables[0].name == "users"
    assert manifest.total_rows == 2


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"format": "other"}, "not an AmigoACT backup"),
        ({"format_version": 99}, "not supported"),
        ({"extra": 1}, "extra"),
        ({"tables": [table_with(), table_with()]}, "listed twice"),
        ({"tables": [table_with(name="users; drop table x")]}, "tables.0.name"),
        ({"tables": [table_with(columns=["id", "id"])]}, "column twice"),
        ({"tables": [table_with(columns=[])]}, "tables.0.columns"),
        ({"tables": [table_with(file="../users.tsv")]}, "unexpected file"),
        ({"tables": [table_with(rows="2")]}, "tables.0.rows"),
        ({"tables": [table_with(rows=-1)]}, "tables.0.rows"),
        ({"tables": [table_with(sha256="abc")]}, "tables.0.sha256"),
    ],
)
def test_invalid_manifest_is_refused(changes: dict[str, Any], message: str) -> None:
    with pytest.raises(BackupError, match=message):
        parse_manifest(as_bytes(manifest_dict(**changes)))


def test_manifest_that_is_not_json_is_refused() -> None:
    with pytest.raises(BackupError, match="not valid JSON"):
        parse_manifest(b"\xff not json")


def test_zip_without_manifest_is_not_a_backup() -> None:
    with pytest.raises(BackupError, match="manifest.json is missing"):
        read_manifest(archive_with({"other.txt": b"x"}))


def test_matching_checksums_pass() -> None:
    archive = archive_with(
        {MANIFEST_NAME: as_bytes(manifest_dict()), data_file_name("users"): DATA}
    )
    verify_archive(archive, read_manifest(archive))


def test_edited_data_file_is_refused() -> None:
    archive = archive_with(
        {
            MANIFEST_NAME: as_bytes(manifest_dict()),
            data_file_name("users"): DATA + b"3\tChi\n",
        }
    )
    with pytest.raises(BackupError, match="checksum"):
        verify_archive(archive, read_manifest(archive))


def test_missing_data_file_is_refused() -> None:
    archive = archive_with({MANIFEST_NAME: as_bytes(manifest_dict())})
    with pytest.raises(BackupError, match="missing"):
        verify_archive(archive, read_manifest(archive))


def test_plan_accepts_matching_tables() -> None:
    manifest = parse_manifest(as_bytes(manifest_dict()))
    plan = plan_restore(manifest, {"users": ["id", "full_name"]})
    assert plan.problems == []
    assert plan.filled_columns == {}
    assert plan.missing_tables == []


def test_plan_fills_new_columns_and_lists_new_tables() -> None:
    manifest = parse_manifest(as_bytes(manifest_dict()))
    target = {"users": ["id", "full_name", "bio"], "skills": ["id"]}
    plan = plan_restore(manifest, target)
    assert plan.problems == []
    assert plan.filled_columns == {"users": ["bio"]}
    assert plan.missing_tables == ["skills"]


def test_plan_refuses_unknown_tables_and_columns() -> None:
    manifest = parse_manifest(as_bytes(manifest_dict()))
    assert plan_restore(manifest, {"users": ["id"]}).problems == [
        "table users has columns schema.sql lacks: full_name"
    ]
    assert plan_restore(manifest, {}).problems == [
        "table users does not exist in schema.sql"
    ]
