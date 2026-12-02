"""Granting and revoking platform roles."""

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import status
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from src.auth.errors import api_error
from src.models.auth import User
from src.models.organizations import Role
from src.models.platform import PlatformUserRole
from src.platform_admin.access import (
    bootstrap_emails,
    has_effective_bootstrap_admin,
    is_bootstrap_admin,
)
from src.platform_admin.audit import write_audit
from src.platform_admin.permissions import ADMIN_ROLE, ROLE_CODES
from src.platform_admin.schemas import PlatformAdminResponse
from src.platform_admin.signals import (
    platform_changed,
    platform_revoked,
    revoke_platform_topic,
)
from src.validation import validation_failure


def last_admin_revoke_blocked(
    remaining_admins: int, bootstrap_safety_net: bool
) -> bool:
    """The last administrator may only be revoked when a bootstrap safety net exists."""
    return remaining_admins == 0 and not bootstrap_safety_net


def _count_remaining_admins(db: Session, user_id: uuid.UUID) -> int:
    """Non-expired administrator grants besides the target's own, and only the ones
    whose user can still sign in. A grant nobody can use is no safety net."""
    return (
        db.scalar(
            select(func.count())
            .select_from(PlatformUserRole)
            .join(Role, Role.id == PlatformUserRole.role_id)
            .join(User, User.id == PlatformUserRole.user_id)
            .where(
                Role.org_id.is_(None),
                Role.code == ADMIN_ROLE,
                PlatformUserRole.user_id != user_id,
                User.status == "active",
                or_(
                    PlatformUserRole.expires_at.is_(None),
                    PlatformUserRole.expires_at > datetime.now(UTC),
                ),
            )
        )
        or 0
    )


def _role(db: Session, code: str) -> Role:
    role = db.scalar(select(Role).where(Role.org_id.is_(None), Role.code == code))
    if role is None:
        raise api_error(status.HTTP_404_NOT_FOUND, "platform_role_not_found")
    return role


# Serializes every change to platform grants, so two administrators revoking or
# demoting each other at once cannot both pass the last-administrator guard.
GRANT_LOCK_KEY = 0x504C4154


def _lock_grants(db: Session) -> None:
    db.execute(select(func.pg_advisory_xact_lock(GRANT_LOCK_KEY)))


def _active_grants(
    db: Session, user_id: uuid.UUID
) -> list[tuple[PlatformUserRole, str]]:
    now = datetime.now(UTC)
    rows = db.execute(
        select(PlatformUserRole, Role.code)
        .join(Role, Role.id == PlatformUserRole.role_id)
        .where(
            PlatformUserRole.user_id == user_id,
            Role.org_id.is_(None),
            Role.code.in_(ROLE_CODES),
            or_(
                PlatformUserRole.expires_at.is_(None),
                PlatformUserRole.expires_at > now,
            ),
        )
        .order_by(Role.code)
    ).all()
    return [(grant, code) for grant, code in rows]


def _guard_last_admin(db: Session, user_id: uuid.UUID) -> None:
    """Call when the target loses platform_admin. A bootstrap-effective target keeps
    full access without the grant, so they count as the safety net themselves."""
    remaining = _count_remaining_admins(db, user_id)
    if last_admin_revoke_blocked(remaining, has_effective_bootstrap_admin(db)):
        raise api_error(status.HTTP_409_CONFLICT, "platform_last_admin")


def _target(db: Session, user_id: uuid.UUID) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise api_error(status.HTTP_404_NOT_FOUND, "platform_admin_not_found")
    return user


def list_admins(db: Session) -> list[PlatformAdminResponse]:
    now = datetime.now(UTC)
    rows = db.execute(
        select(
            User, Role.code, PlatformUserRole.granted_at, PlatformUserRole.expires_at
        )
        .join(PlatformUserRole, PlatformUserRole.user_id == User.id)
        .join(Role, Role.id == PlatformUserRole.role_id)
        .where(
            Role.org_id.is_(None),
            Role.code.in_(ROLE_CODES),
            or_(
                PlatformUserRole.expires_at.is_(None),
                PlatformUserRole.expires_at > now,
            ),
        )
        .order_by(User.email, Role.code)
    ).all()
    by_user: dict[uuid.UUID, PlatformAdminResponse] = {}
    for user, code, granted_at, expires_at in rows:
        item = by_user.setdefault(
            user.id,
            PlatformAdminResponse(
                user_id=user.id,
                email=user.email,
                full_name=user.full_name,
                roles=[],
                bootstrap=False,
                granted_at=granted_at,
                expires_at=expires_at,
                last_login_at=user.last_login_at,
            ),
        )
        item.roles.append(code)
    configured = bootstrap_emails()
    if configured:
        users = db.scalars(
            select(User).where(
                func.lower(User.email).in_(configured), User.status == "active"
            )
        ).all()
        for user in users:
            if user.email_verified_at is None:
                continue
            existing = by_user.get(user.id)
            if existing is None:
                by_user[user.id] = PlatformAdminResponse(
                    user_id=user.id,
                    email=user.email,
                    full_name=user.full_name,
                    roles=[ADMIN_ROLE],
                    bootstrap=True,
                    granted_at=None,
                    expires_at=None,
                    last_login_at=user.last_login_at,
                )
            else:
                existing.bootstrap = True
                if ADMIN_ROLE not in existing.roles:
                    existing.roles.append(ADMIN_ROLE)
    return sorted(by_user.values(), key=lambda item: item.email)


MAX_GRANT_DAYS = 366


def grant_expiry_error(expires_at: datetime | None, now: datetime) -> str | None:
    """A timed grant must end in the future and within a year."""
    if expires_at is None:
        return None
    if expires_at <= now:
        return "expires_at_past"
    if expires_at > now + timedelta(days=MAX_GRANT_DAYS):
        return "expires_at_too_far"
    return None


def _clear_expired(db: Session, user_id: uuid.UUID, role_id: uuid.UUID) -> None:
    """An expired grant keeps its row, which would block the primary key."""
    db.execute(
        delete(PlatformUserRole).where(
            PlatformUserRole.user_id == user_id, PlatformUserRole.role_id == role_id
        )
    )


def grant_admin(
    db: Session,
    email: str,
    role_code: str,
    actor: User,
    ip: str | None,
    expires_at: datetime | None = None,
) -> PlatformAdminResponse:
    problem = grant_expiry_error(expires_at, datetime.now(UTC))
    if problem:
        raise validation_failure({"expires_at": problem})
    user = db.scalar(select(User).where(User.email == email))
    if user is None or user.status != "active":
        raise api_error(status.HTTP_404_NOT_FOUND, "user_not_found")
    if user.email_verified_at is None:
        raise api_error(status.HTTP_409_CONFLICT, "platform_email_unverified")
    role = _role(db, role_code)
    _lock_grants(db)
    if _active_grants(db, user.id):
        raise api_error(status.HTTP_409_CONFLICT, "platform_role_already_granted")
    granted_at = datetime.now(UTC)
    _clear_expired(db, user.id, role.id)
    db.add(
        PlatformUserRole(
            user_id=user.id,
            role_id=role.id,
            granted_by=actor.id,
            granted_at=granted_at,
            expires_at=expires_at,
        )
    )
    write_audit(
        db,
        actor_id=actor.id,
        action="platform.admin.grant",
        resource_type="user",
        resource_id=user.id,
        ip=ip,
        metadata={
            "role": role_code,
            "email": user.email,
            "expires_at": expires_at.isoformat() if expires_at else None,
        },
    )
    platform_changed(db, "admin", user.id)
    db.commit()
    return PlatformAdminResponse(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        roles=[role_code],
        bootstrap=user.email.lower() in bootstrap_emails(),
        granted_at=granted_at,
        expires_at=expires_at,
        last_login_at=user.last_login_at,
    )


def change_role(
    db: Session, user_id: uuid.UUID, role_code: str, actor: User, ip: str | None
) -> PlatformAdminResponse:
    """Replace every platform grant of the target with one grant of role_code."""
    if user_id == actor.id:
        raise api_error(status.HTTP_409_CONFLICT, "platform_cannot_change_self")
    role = _role(db, role_code)
    _lock_grants(db)
    grants = _active_grants(db, user_id)
    if not grants:
        raise api_error(status.HTTP_404_NOT_FOUND, "platform_admin_not_found")
    previous = [code for _grant, code in grants]
    if previous == [role_code]:
        raise api_error(status.HTTP_409_CONFLICT, "platform_role_unchanged")
    if ADMIN_ROLE in previous and role_code != ADMIN_ROLE:
        _guard_last_admin(db, user_id)
    target = _target(db, user_id)
    # A timed grant keeps its end date through a role change.
    ends = [grant.expires_at for grant, _code in grants if grant.expires_at]
    expires_at = min(ends) if ends else None
    for grant, _code in grants:
        db.delete(grant)
    db.flush()
    _clear_expired(db, user_id, role.id)
    granted_at = datetime.now(UTC)
    db.add(
        PlatformUserRole(
            user_id=user_id,
            role_id=role.id,
            granted_by=actor.id,
            granted_at=granted_at,
            expires_at=expires_at,
        )
    )
    write_audit(
        db,
        actor_id=actor.id,
        action="platform.admin.role_change",
        resource_type="user",
        resource_id=user_id,
        ip=ip,
        metadata={"from": previous, "to": role_code, "email": target.email},
    )
    platform_changed(db, "admin", user_id)
    db.commit()
    return PlatformAdminResponse(
        user_id=user_id,
        email=target.email,
        full_name=target.full_name,
        roles=[role_code],
        bootstrap=target.email.lower() in bootstrap_emails()
        and target.email_verified_at is not None,
        granted_at=granted_at,
        expires_at=expires_at,
        last_login_at=target.last_login_at,
    )


def revoke_admin(
    db: Session, user_id: uuid.UUID, actor: User, ip: str | None, reason: str
) -> None:
    """Remove every platform grant of the target."""
    if user_id == actor.id:
        raise api_error(status.HTTP_409_CONFLICT, "platform_cannot_revoke_self")
    _lock_grants(db)
    grants = _active_grants(db, user_id)
    if not grants:
        raise api_error(status.HTTP_404_NOT_FOUND, "platform_admin_not_found")
    roles = [code for _grant, code in grants]
    if ADMIN_ROLE in roles:
        _guard_last_admin(db, user_id)
    target = _target(db, user_id)
    for grant, _code in grants:
        db.delete(grant)
    write_audit(
        db,
        actor_id=actor.id,
        action="platform.admin.revoke",
        resource_type="user",
        resource_id=user_id,
        ip=ip,
        metadata={"roles": roles, "email": target.email, "reason": reason},
    )
    platform_changed(db, "admin", user_id)
    if not is_bootstrap_admin(target):
        platform_revoked(db, user_id, reason)
        revoke_platform_topic(db, user_id)
    db.commit()
