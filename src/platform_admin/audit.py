"""Writing and reading the platform access audit log."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.models.auth import User
from src.models.organizations import Organization
from src.models.platform import AccessAuditLog
from src.pagination import count_rows
from src.platform_admin.schemas import AuditLogPage, AuditLogResponse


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
