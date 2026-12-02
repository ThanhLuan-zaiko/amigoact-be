"""CSV exports of the organization list and the audit log.

Headers are stable English codes; the interface translates them. Values that a
spreadsheet would read as a formula are prefixed with a quote.
"""

import csv
import io
import json
from collections.abc import Iterable, Sequence
from datetime import datetime

from sqlalchemy.orm import Session

from src.models.auth import User
from src.platform_admin.audit import audit_items, audit_query, write_audit
from src.platform_admin.params import AuditFilterParams
from src.platform_admin.queries import OrgFilters, filtered_query, org_counts

EXPORT_LIMIT = 5000
BOM = chr(0xFEFF)
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")

ORG_COLUMNS = (
    "name",
    "slug",
    "org_type",
    "state",
    "legal_status",
    "visibility",
    "owner_name",
    "owner_email",
    "members",
    "activities",
    "created_at",
    "verified_at",
)
AUDIT_COLUMNS = (
    "occurred_at",
    "action",
    "result",
    "actor_name",
    "actor_email",
    "organization",
    "target_email",
    "ip",
    "details",
)

Cell = str | int | float | datetime | None


def safe_cell(value: Cell) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.isoformat()
    text = str(value)
    if text.startswith(FORMULA_START):
        return f"'{text}"
    return text


def csv_text(columns: Sequence[str], rows: Iterable[Sequence[Cell]]) -> str:
    """A CSV document with a byte order mark, so spreadsheets read it as UTF-8."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(columns)
    for row in rows:
        writer.writerow([safe_cell(value) for value in row])
    return BOM + buffer.getvalue()


def _record(db: Session, actor: User, kind: str, rows: int, ip: str | None) -> None:
    write_audit(
        db,
        actor_id=actor.id,
        action="platform.export",
        resource_type=kind,
        ip=ip,
        metadata={"kind": kind, "rows": rows},
    )
    db.commit()


def organizations_csv(
    db: Session, filters: OrgFilters, actor: User, ip: str | None
) -> str:
    rows = db.execute(filtered_query(filters).limit(EXPORT_LIMIT)).all()
    counts = org_counts(db, [org.id for org, _owner in rows])
    lines = []
    for org, owner in rows:
        state = "deleted" if org.deleted_at else org.status
        visibility = (
            "hidden"
            if org.platform_hidden
            else ("public" if org.listed_publicly else "unlisted")
        )
        lines.append(
            (
                org.name,
                org.slug,
                org.org_type,
                state,
                org.legal_status,
                visibility,
                owner.full_name,
                owner.email,
                counts.members.get(org.id, 0),
                counts.activities.get(org.id, 0),
                org.created_at,
                org.verified_at,
            )
        )
    _record(db, actor, "organizations", len(lines), ip)
    return csv_text(ORG_COLUMNS, lines)


def audit_csv(
    db: Session, filters: AuditFilterParams, actor: User, ip: str | None
) -> str:
    query = audit_query(
        action=filters.action,
        org_id=filters.org_id,
        actor_id=filters.actor_id,
        since=filters.since,
        until=filters.until,
        result=filters.result,
    )
    rows = db.scalars(query.limit(EXPORT_LIMIT)).all()
    items = audit_items(db, rows)
    lines = [
        (
            item.occurred_at,
            item.action,
            item.result,
            item.actor_name,
            item.actor_email,
            item.organization_name,
            item.target_email,
            item.ip,
            json.dumps(item.metadata, ensure_ascii=False) if item.metadata else None,
        )
        for item in items
    ]
    _record(db, actor, "audit_logs", len(lines), ip)
    return csv_text(AUDIT_COLUMNS, lines)
