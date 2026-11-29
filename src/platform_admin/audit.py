"""Writing and reading the platform access audit log."""

import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import func, select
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


def list_audit_logs(
    db: Session,
    *,
    action: str | None,
    org_id: uuid.UUID | None,
    actor_id: uuid.UUID | None,
    limit: int,
    offset: int,
) -> AuditLogPage:
    query = select(AccessAuditLog)
    if action:
        query = query.where(AccessAuditLog.action == action)
    if org_id:
        query = query.where(AccessAuditLog.org_id == org_id)
    if actor_id:
        query = query.where(AccessAuditLog.actor_id == actor_id)
    query = query.order_by(AccessAuditLog.occurred_at.desc(), AccessAuditLog.log_id)
    rows = db.scalars(query.limit(limit + 1).offset(offset)).all()
    user_ids = {row.actor_id for row in rows if row.actor_id}
    org_ids = {row.org_id for row in rows if row.org_id}
    users = (
        {
            user.id: user
            for user in db.scalars(select(User).where(User.id.in_(user_ids))).all()
        }
        if user_ids
        else {}
    )
    orgs = (
        {
            org.id: org
            for org in db.scalars(
                select(Organization).where(Organization.id.in_(org_ids))
            ).all()
        }
        if org_ids
        else {}
    )
    return AuditLogPage(
        items=[
            AuditLogResponse(
                log_id=row.log_id,
                occurred_at=row.occurred_at,
                actor_id=row.actor_id,
                actor_name=(
                    users[row.actor_id].full_name if row.actor_id in users else None
                ),
                actor_email=(
                    users[row.actor_id].email if row.actor_id in users else None
                ),
                org_id=row.org_id,
                organization_name=(
                    orgs[row.org_id].name if row.org_id in orgs else None
                ),
                organization_slug=(
                    orgs[row.org_id].slug if row.org_id in orgs else None
                ),
                action=row.action,
                resource_type=row.resource_type,
                resource_id=row.resource_id,
                result=row.result,
                ip=row.ip,
                metadata=row.metadata_json,
            )
            for row in rows[:limit]
        ],
        next_offset=offset + limit if len(rows) > limit else None,
        total=count_rows(db, query),
    )


SUMMARY_ACTION_LIMIT = 8


def day_series(today: date, days: int) -> list[date]:
    """The `days` dates ending at `today`, oldest first."""
    first = today - timedelta(days=days - 1)
    return [first + timedelta(days=index) for index in range(days)]


def audit_summary(db: Session, *, days: int) -> AuditLogSummary:
    """Action totals and a per-day series over the last `days` UTC days."""
    window = day_series(datetime.now(UTC).date(), days)
    since = datetime.combine(window[0], time.min, tzinfo=UTC)
    in_window = AccessAuditLog.occurred_at >= since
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
        by_action=[
            AuditActionCount(action=row[0], count=row[1]) for row in action_rows
        ],
        by_day=[AuditDayCount(day=day, count=per_day.get(day, 0)) for day in window],
    )
