"""Accounts as the platform team sees them: search, memberships, and locking."""

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from src.auth.errors import api_error
from src.auth.sessions import revoke_user_sessions
from src.models.auth import AuthSession, User
from src.models.organizations import Organization, OrganizationMember
from src.models.platform import ContentReport
from src.organizations.signals import member_topics
from src.pagination import count_rows
from src.platform_admin.access import get_platform_access
from src.platform_admin.audit import write_audit
from src.platform_admin.signals import account_suspended, platform_changed
from src.platform_admin.user_schemas import (
    PlatformUserDetail,
    PlatformUserMembership,
    PlatformUserPage,
    PlatformUserSummary,
)
from src.realtime import bus
from src.realtime.names import user_topic

ACTIVE = "active"
SUSPENDED = "suspended"


def load_user(db: Session, user_id: uuid.UUID) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise api_error(status.HTTP_404_NOT_FOUND, "user_not_found")
    return user


def _organization_count(db: Session, user_id: uuid.UUID) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(OrganizationMember)
            .where(
                OrganizationMember.user_id == user_id,
                OrganizationMember.status == ACTIVE,
            )
        )
        or 0
    )


def _summary(db: Session, user: User) -> PlatformUserSummary:
    return PlatformUserSummary(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        status=user.status,
        account_type=user.account_type,
        email_verified=user.email_verified_at is not None,
        created_at=user.created_at,
        last_login_at=user.last_login_at,
        organization_count=_organization_count(db, user.id),
        platform_roles=list(get_platform_access(db, user).roles),
    )


def _sort_column(key: str) -> Any:
    if key == "name":
        return func.lower(User.full_name)
    if key == "last_login_at":
        return User.last_login_at
    return User.created_at


def list_users(
    db: Session,
    *,
    search: str | None,
    state: str,
    sort: str,
    direction: str,
    limit: int,
    offset: int,
) -> PlatformUserPage:
    query = select(User)
    if state != "all":
        query = query.where(User.status == state)
    if search:
        like = f"%{search}%"
        query = query.where(
            or_(
                User.full_name.ilike(like), User.email.ilike(like), User.phone == search
            )
        )
    column = _sort_column(sort)
    ordered = column.asc() if direction == "asc" else column.desc()
    query = query.order_by(ordered.nulls_last(), User.id)
    rows = db.scalars(query.limit(limit + 1).offset(offset)).all()
    return PlatformUserPage(
        items=[_summary(db, user) for user in rows[:limit]],
        next_offset=offset + limit if len(rows) > limit else None,
        total=count_rows(db, query),
    )


def _memberships(db: Session, user_id: uuid.UUID) -> list[PlatformUserMembership]:
    rows = db.execute(
        select(Organization, OrganizationMember)
        .outerjoin(
            OrganizationMember,
            (OrganizationMember.org_id == Organization.id)
            & (OrganizationMember.user_id == user_id),
        )
        .where(
            or_(
                Organization.owner_id == user_id,
                OrganizationMember.user_id == user_id,
            )
        )
        .order_by(Organization.name)
    ).all()
    return [
        PlatformUserMembership(
            org_id=org.id,
            name=org.name,
            slug=org.slug,
            org_status="deleted" if org.deleted_at else org.status,
            member_status=member.status if member else None,
            is_owner=org.owner_id == user_id,
            joined_at=member.joined_at if member else None,
        )
        for org, member in rows
    ]


def detail(db: Session, user: User) -> PlatformUserDetail:
    now = datetime.now(UTC)
    sessions = (
        db.scalar(
            select(func.count())
            .select_from(AuthSession)
            .where(
                AuthSession.user_id == user.id,
                AuthSession.revoked_at.is_(None),
                or_(AuthSession.expires_at.is_(None), AuthSession.expires_at > now),
            )
        )
        or 0
    )
    reports = (
        db.scalar(
            select(func.count())
            .select_from(ContentReport)
            .where(ContentReport.reporter_id == user.id)
        )
        or 0
    )
    return PlatformUserDetail(
        **_summary(db, user).model_dump(),
        phone=user.phone,
        profile_visibility=user.profile_visibility,
        last_seen_at=user.last_seen_at,
        active_sessions=sessions,
        reports_filed=reports,
        memberships=_memberships(db, user.id),
    )


def suspension_error(
    *, target_status: str, suspend: bool, is_self: bool, is_staff: bool
) -> str | None:
    """Why a lock or unlock cannot happen, or None."""
    if target_status == "deleted":
        return "user_deleted"
    if suspend:
        if is_self:
            return "platform_cannot_suspend_self"
        if is_staff:
            return "platform_user_protected"
        if target_status == SUSPENDED:
            return "user_already_suspended"
        return None
    if target_status != SUSPENDED:
        return "user_not_suspended"
    return None


def set_suspended(
    db: Session,
    user: User,
    suspend: bool,
    text: str | None,
    actor: User,
    ip: str | None,
) -> PlatformUserDetail:
    problem = suspension_error(
        target_status=user.status,
        suspend=suspend,
        is_self=user.id == actor.id,
        is_staff=bool(get_platform_access(db, user).permissions),
    )
    if problem:
        raise api_error(status.HTTP_409_CONFLICT, problem)
    user.status = SUSPENDED if suspend else ACTIVE
    if suspend:
        revoke_user_sessions(db, user.id)
        org_ids = db.scalars(
            select(OrganizationMember.org_id).where(
                OrganizationMember.user_id == user.id,
                OrganizationMember.status == ACTIVE,
            )
        ).all()
        account_suspended(db, user.id, text)
        topics = [user_topic(user.id)]
        for org_id in org_ids:
            topics.extend(member_topics(db, org_id, user.id))
        bus.revoke(db, user.id, topics)
        action = "platform.user.suspend"
        metadata: dict[str, Any] = {"reason": text, "email": user.email}
    else:
        action = "platform.user.unsuspend"
        metadata = {"note": text, "email": user.email}
    write_audit(
        db,
        actor_id=actor.id,
        action=action,
        resource_type="user",
        resource_id=user.id,
        ip=ip,
        metadata=metadata,
    )
    platform_changed(db, "user", user.id)
    db.commit()
    return detail(db, user)
