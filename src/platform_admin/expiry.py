"""A heads-up before a timed platform grant ends.

The backend has no scheduler, so the reminder goes out when the person next
opens the app (GET /platform/access runs on every admin page and screen). An
audit row marks each grant as reminded, so the notice and any email go out
once per grant even when in-app notifications are switched off.
"""

import math
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.models.auth import User
from src.models.organizations import Role
from src.models.platform import AccessAuditLog, PlatformUserRole
from src.notifications.events import notify
from src.platform_admin.audit import write_audit
from src.platform_admin.permissions import ROLE_CODES

REMIND_BEFORE = timedelta(days=3)
REMINDED = "platform.admin.expiry_reminder"


def days_left(expires_at: datetime, now: datetime) -> int:
    """Whole days left, never below one while the grant still holds."""
    return max(1, math.ceil((expires_at - now) / timedelta(days=1)))


def remind_expiring(db: Session, user: User) -> int:
    """Notify the person about grants ending within REMIND_BEFORE. Returns how many."""
    now = datetime.now(UTC)
    grants = db.execute(
        select(PlatformUserRole, Role.code)
        .join(Role, Role.id == PlatformUserRole.role_id)
        .where(
            PlatformUserRole.user_id == user.id,
            Role.org_id.is_(None),
            Role.code.in_(ROLE_CODES),
            PlatformUserRole.expires_at.is_not(None),
            PlatformUserRole.expires_at > now,
            PlatformUserRole.expires_at <= now + REMIND_BEFORE,
        )
    ).all()
    sent = 0
    for grant, code in grants:
        assert grant.expires_at is not None
        key = grant.expires_at.isoformat()
        already = db.scalar(
            select(AccessAuditLog.log_id)
            .where(
                AccessAuditLog.actor_id == user.id,
                AccessAuditLog.action == REMINDED,
                AccessAuditLog.metadata_json["expires_at"].astext == key,
            )
            .limit(1)
        )
        if already is not None:
            continue
        notify(
            db,
            user.id,
            "platform_role_expiring",
            {"role": code, "expires_at": key, "days": days_left(grant.expires_at, now)},
        )
        write_audit(
            db,
            actor_id=user.id,
            action=REMINDED,
            resource_type="user",
            resource_id=user.id,
            metadata={"role": code, "expires_at": key},
        )
        sent += 1
    if sent:
        db.commit()
    return sent
