"""Provisioning helpers for the first platform administrator account."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.auth.passwords import hash_password
from src.auth.schemas import RegisterRequest
from src.models.auth import User
from src.models.organizations import Role
from src.models.platform import PlatformUserRole
from src.platform_admin.permissions import ADMIN_ROLE


@dataclass(frozen=True)
class ProvisionResult:
    email: str
    user_id: uuid.UUID
    created: bool
    password_changed: bool
    verification_changed: bool
    role_changed: bool


def configured_emails(raw: str) -> tuple[str, ...]:
    """Configured bootstrap emails, normalized and without duplicates."""
    seen: set[str] = set()
    emails: list[str] = []
    for item in raw.split(","):
        email = item.strip().lower()
        if email and email not in seen:
            seen.add(email)
            emails.append(email)
    return tuple(emails)


def choose_bootstrap_email(raw: str, requested: str | None = None) -> str:
    emails = configured_emails(raw)
    if not emails:
        raise ValueError("PLATFORM_ADMIN_EMAILS is empty")
    if requested is None:
        return emails[0]
    normalized = requested.strip().lower()
    if normalized not in emails:
        raise ValueError("the selected email is not in PLATFORM_ADMIN_EMAILS")
    return normalized


def validate_new_account(email: str, password: str, full_name: str) -> RegisterRequest:
    if not password:
        raise ValueError("PLATFORM_ADMIN_PASSWORD is empty")
    try:
        return RegisterRequest(email=email, password=password, full_name=full_name)
    except ValidationError as exc:
        details = "; ".join(
            f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
            for error in exc.errors()
        )
        raise ValueError(f"invalid platform administrator account: {details}") from exc


def _platform_admin_role(db: Session) -> Role:
    role = db.scalar(select(Role).where(Role.org_id.is_(None), Role.code == ADMIN_ROLE))
    if role is None:
        raise ValueError(
            "platform_admin role is missing; load the current schema first"
        )
    return role


def provision_platform_admin(
    db: Session,
    *,
    email: str,
    password: str,
    full_name: str,
    reset_password: bool = False,
) -> ProvisionResult:
    """Create or repair the account and grant the database-backed admin role.

    The caller commits. An existing password is never changed unless reset_password
    is true, so running the provisioning script again is safe.
    """
    normalized = email.strip().lower()
    user = db.scalar(select(User).where(User.email == normalized))
    created = False
    password_changed = False
    verification_changed = False
    now = datetime.now(UTC)

    if user is None:
        payload = validate_new_account(normalized, password, full_name)
        user = User(
            id=uuid.uuid7(),
            email=payload.email,
            password_hash=hash_password(payload.password),
            full_name=payload.full_name,
            account_type="individual",
        )
        db.add(user)
        db.flush()
        created = True
        password_changed = True
    elif user.status != "active":
        raise ValueError("the matching user exists but is not active")
    elif reset_password:
        payload = validate_new_account(normalized, password, user.full_name)
        user.password_hash = hash_password(payload.password)
        password_changed = True

    if user.email_verified_at is None:
        user.email_verified_at = now
        verification_changed = True

    role = _platform_admin_role(db)
    grant = db.scalar(
        select(PlatformUserRole).where(
            PlatformUserRole.user_id == user.id,
            PlatformUserRole.role_id == role.id,
        )
    )
    role_changed = False
    if grant is None:
        db.add(
            PlatformUserRole(
                user_id=user.id,
                role_id=role.id,
                granted_by=None,
                granted_at=now,
            )
        )
        role_changed = True
    elif grant.expires_at is not None:
        grant.expires_at = None
        role_changed = True

    return ProvisionResult(
        email=user.email,
        user_id=user.id,
        created=created,
        password_changed=password_changed,
        verification_changed=verification_changed,
        role_changed=role_changed,
    )
