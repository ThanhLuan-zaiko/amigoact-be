"""Resolve who may use the platform administration center."""

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from fastapi import status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from src.auth.errors import api_error
from src.config import get_platform_settings
from src.models.auth import User
from src.models.organizations import Role, RolePermission
from src.models.platform import AccessAuditLog, PlatformUserRole
from src.platform_admin.permissions import ADMIN_ROLE, ROLE_CODES


@dataclass(frozen=True)
class PlatformAccess:
    permissions: frozenset[str] = field(default_factory=frozenset)
    roles: tuple[str, ...] = ()
    bootstrap: bool = False

    def has(self, permission: str) -> bool:
        return permission in self.permissions


def bootstrap_emails() -> frozenset[str]:
    raw = get_platform_settings().platform_admin_emails
    return frozenset(item.strip().lower() for item in raw.split(",") if item.strip())


def is_bootstrap_admin(user: User) -> bool:
    """The root administrator comes from .env and only after their email is verified."""
    return (
        user.email_verified_at is not None and user.email.lower() in bootstrap_emails()
    )


def has_effective_bootstrap_admin(db: Session) -> bool:
    """A configured email is only a safety net when its user can actually sign in:
    registered, email verified, and active."""
    configured = bootstrap_emails()
    if not configured:
        return False
    user = db.scalar(
        select(User.id)
        .where(
            func.lower(User.email).in_(configured),
            User.email_verified_at.is_not(None),
            User.status == "active",
        )
        .limit(1)
    )
    return user is not None


def get_platform_access(db: Session, user: User) -> PlatformAccess:
    bootstrap = is_bootstrap_admin(user)
    now = datetime.now(UTC)
    rows = db.execute(
        select(Role.code, RolePermission.permission_code)
        .join(PlatformUserRole, PlatformUserRole.role_id == Role.id)
        .outerjoin(RolePermission, RolePermission.role_id == Role.id)
        .where(
            PlatformUserRole.user_id == user.id,
            Role.org_id.is_(None),
            Role.code.in_(ROLE_CODES),
            or_(
                PlatformUserRole.expires_at.is_(None),
                PlatformUserRole.expires_at > now,
            ),
        )
    ).all()
    roles = tuple(sorted({code for code, _permission in rows}))
    permissions = {permission for _code, permission in rows if permission}
    if bootstrap:
        from src.platform_admin.permissions import ALL

        permissions.update(ALL)
        if ADMIN_ROLE not in roles:
            roles = tuple(sorted({*roles, ADMIN_ROLE}))
    return PlatformAccess(
        permissions=frozenset(permissions), roles=roles, bootstrap=bootstrap
    )


DENIED_ACTION = "platform.access.denied"
# One denied row per person and permission in this window, so a page that keeps
# retrying cannot flood the log.
DENIED_WINDOW = timedelta(minutes=10)


def _record_denied(db: Session, user: User, permission: str) -> None:
    """Log a refused platform call. Only the permission code is stored."""
    from src.platform_admin.audit import write_audit

    since = datetime.now(UTC) - DENIED_WINDOW
    recent = db.scalar(
        select(AccessAuditLog.log_id)
        .where(
            AccessAuditLog.actor_id == user.id,
            AccessAuditLog.action == DENIED_ACTION,
            AccessAuditLog.occurred_at >= since,
            AccessAuditLog.metadata_json["permission"].astext == permission,
        )
        .limit(1)
    )
    if recent is not None:
        return
    write_audit(
        db,
        actor_id=user.id,
        action=DENIED_ACTION,
        result="denied",
        metadata={"permission": permission},
    )
    # The request fails right after this, so the row is saved on its own.
    db.commit()


def require_platform_permission(
    db: Session, user: User, permission: str
) -> PlatformAccess:
    access = get_platform_access(db, user)
    if not access.has(permission):
        _record_denied(db, user, permission)
        raise api_error(status.HTTP_403_FORBIDDEN, "platform_forbidden")
    return access


def active_role_user_ids(db: Session, role_code: str) -> set[uuid.UUID]:
    now = datetime.now(UTC)
    rows = db.scalars(
        select(PlatformUserRole.user_id)
        .join(Role, Role.id == PlatformUserRole.role_id)
        .where(
            Role.org_id.is_(None),
            Role.code == role_code,
            or_(
                PlatformUserRole.expires_at.is_(None),
                PlatformUserRole.expires_at > now,
            ),
        )
    )
    return set(rows)
