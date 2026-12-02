"""Writing and reading the platform access audit log."""

import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import Select, and_, func, select, true
from sqlalchemy.orm import Session

from src.models.auth import User
from src.models.organizations import Organization
from src.models.platform import AccessAuditLog
from src.pagination import count_rows
from src.platform_admin.schemas import (
    AuditActionCount,
    AuditDayCount,
    AuditLogPage,
    AuditLogResponse,
    AuditLogSummary,
)


def write_audit(
    db: Session,
    *,
    actor_id: uuid.UUID,
    action: str,
    org_id: uuid.UUID | None = None,
    resource_type: str | None = None,
    resource_id: uuid.UUID | None = None,
    result: str = "allowed",
    ip: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    db.add(
        AccessAuditLog(
            log_id=uuid.uuid7(),
            occurred_at=datetime.now(UTC),
            actor_id=actor_id,
            action=action,
            org_id=org_id,
            resource_type=resource_type,
            resource_id=resource_id,
            result=result,
            ip=ip,
            metadata_json=metadata,
        )
    )


def _aware(moment: datetime) -> datetime:
    """A moment without a zone is read as UTC."""
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _by_id(db: Session, model: Any, ids: set[uuid.UUID]) -> dict[uuid.UUID, Any]:
    if not ids:
        return {}
    return {row.id: row for row in db.scalars(select(model).where(model.id.in_(ids)))}


def audit_query(
    *,
    action: str | None = None,
    org_id: uuid.UUID | None = None,
    actor_id: uuid.UUID | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    result: str | None = None,
) -> Select[AccessAuditLog]:
    """The filtered log, newest first, before paging."""
    query = select(AccessAuditLog)
    if result:
        query = query.where(AccessAuditLog.result == result)
    if action:
        query = query.where(AccessAuditLog.action == action)
    if org_id:
        query = query.where(AccessAuditLog.org_id == org_id)
    if actor_id:
        query = query.where(AccessAuditLog.actor_id == actor_id)
    if since:
        query = query.where(AccessAuditLog.occurred_at >= _aware(since))
    if until:
        query = query.where(AccessAuditLog.occurred_at < _aware(until))
    return query.order_by(AccessAuditLog.occurred_at.desc(), AccessAuditLog.log_id)


def audit_items(db: Session, rows: Sequence[AccessAuditLog]) -> list[AuditLogResponse]:
    """Rows with the names of their actor, organization, and target person."""
    # Grants and revokes act on a person: resolve them like the actor.
    target_ids = {
        row.resource_id
        for row in rows
        if row.resource_type == "user" and row.resource_id
    }
    users = _by_id(
        db, User, {row.actor_id for row in rows if row.actor_id} | target_ids
    )
    orgs = _by_id(db, Organization, {row.org_id for row in rows if row.org_id})
    items = []
    for row in rows:
        actor = users.get(row.actor_id) if row.actor_id else None
        org = orgs.get(row.org_id) if row.org_id else None
        target = (
            users.get(row.resource_id)
            if row.resource_type == "user" and row.resource_id
            else None
        )
        items.append(
            AuditLogResponse(
                log_id=row.log_id,
                occurred_at=row.occurred_at,
                actor_id=row.actor_id,
                actor_name=actor.full_name if actor else None,
                actor_email=actor.email if actor else None,
                org_id=row.org_id,
                organization_name=org.name if org else None,
                organization_slug=org.slug if org else None,
                action=row.action,
                resource_type=row.resource_type,
                resource_id=row.resource_id,
                target_name=target.full_name if target else None,
                target_email=target.email if target else None,
                result=row.result,
                ip=row.ip,
                metadata=row.metadata_json,
            )
        )
    return items


def list_audit_logs(
    db: Session,
    *,
    action: str | None,
    org_id: uuid.UUID | None,
    actor_id: uuid.UUID | None,
    since: datetime | None = None,
    until: datetime | None = None,
    result: str | None = None,
    limit: int,
    offset: int,
) -> AuditLogPage:
    query = audit_query(
        action=action,
        org_id=org_id,
        actor_id=actor_id,
        since=since,
        until=until,
        result=result,
    )
    rows = db.scalars(query.limit(limit + 1).offset(offset)).all()
    return AuditLogPage(
        items=audit_items(db, rows[:limit]),
        next_offset=offset + limit if len(rows) > limit else None,
        total=count_rows(db, query),
    )


SUMMARY_ACTION_LIMIT = 8


def day_series(today: date, days: int) -> list[date]:
    """The `days` dates ending at `today`, oldest first."""
    first = today - timedelta(days=days - 1)
    return [first + timedelta(days=index) for index in range(days)]


def audit_summary(
    db: Session,
    *,
    days: int,
    org_id: uuid.UUID | None = None,
    actor_id: uuid.UUID | None = None,
) -> AuditLogSummary:
    """Action totals and a per-day series over the last `days` UTC days, narrowed
    to one organization or one actor when the list on the same page is."""
    window = day_series(datetime.now(UTC).date(), days)
    since = datetime.combine(window[0], time.min, tzinfo=UTC)
    in_window = and_(
        AccessAuditLog.occurred_at >= since,
        AccessAuditLog.org_id == org_id if org_id else true(),
        AccessAuditLog.actor_id == actor_id if actor_id else true(),
    )
    day_of = func.date(func.timezone("UTC", AccessAuditLog.occurred_at))

    action_rows = db.execute(
        select(AccessAuditLog.action, func.count())
        .where(in_window)
        .group_by(AccessAuditLog.action)
        .order_by(func.count().desc(), AccessAuditLog.action)
        .limit(SUMMARY_ACTION_LIMIT)
    ).all()
    day_rows = db.execute(
        select(day_of, func.count()).where(in_window).group_by(day_of)
    ).all()
    per_day = {row[0]: row[1] for row in day_rows}

    return AuditLogSummary(
        days=days,
        total=count_rows(db, select(AccessAuditLog).where(in_window)),
        actors=db.scalar(
            select(func.count(func.distinct(AccessAuditLog.actor_id))).where(in_window)
        )
        or 0,
        action_types=db.scalar(
            select(func.count(func.distinct(AccessAuditLog.action))).where(in_window)
        )
        or 0,
        by_action=[
            AuditActionCount(action=row[0], count=row[1]) for row in action_rows
        ],
        by_day=[AuditDayCount(day=day, count=per_day.get(day, 0)) for day in window],
    )
