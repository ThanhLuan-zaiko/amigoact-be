"""Organization moderation and platform totals."""

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.auth.errors import api_error
from src.models.activities import Activity
from src.models.auth import User
from src.models.organizations import Organization, OrganizationMember
from src.models.posts import OrgPost
from src.notifications.events import notify, organization_data
from src.organizations.open_activities import open_activity_count
from src.organizations.service import _activity_count, _volunteer_hours
from src.organizations.signals import lose_membership
from src.pagination import count_rows
from src.platform_admin.audit import write_audit
from src.platform_admin.schemas import (
    PlatformOrganizationDetail,
    PlatformOrganizationPage,
    PlatformOrganizationSummary,
    PlatformStats,
)

ACTIVE = "active"


def load_organization(db: Session, org_id: uuid.UUID) -> Organization:
    org = db.get(Organization, org_id)
    if org is None:
        raise api_error(status.HTTP_404_NOT_FOUND, "organization_not_found")
    return org


def require_live(org: Organization) -> None:
    if org.deleted_at is not None:
        raise api_error(status.HTTP_409_CONFLICT, "organization_deleted")


def _member_count(db: Session, org_id: uuid.UUID) -> int:
    return (
        db.scalar(
            select(func.count())
            .select_from(OrganizationMember)
            .where(
                OrganizationMember.org_id == org_id,
                OrganizationMember.status == ACTIVE,
            )
        )
        or 0
    )


def _summary(
    db: Session, org: Organization, owner: User | None
) -> PlatformOrganizationSummary:
    return PlatformOrganizationSummary(
        id=org.id,
        name=org.name,
        slug=org.slug,
        org_type=org.org_type,
        status=org.status,
        legal_status=org.legal_status,
        listed_publicly=org.listed_publicly,
        platform_hidden=org.platform_hidden,
        owner_id=org.owner_id,
        owner_name=owner.full_name if owner else "",
        owner_email=owner.email if owner else "",
        member_count=_member_count(db, org.id),
        activity_count=_activity_count(db, org.id),
        created_at=org.created_at,
        verified_at=org.verified_at,
        deleted_at=org.deleted_at,
    )


def detail(db: Session, org: Organization) -> PlatformOrganizationDetail:
    owner = db.get(User, org.owner_id)
    return PlatformOrganizationDetail(
        **_summary(db, org, owner).model_dump(),
        description=org.description,
        join_policy=org.join_policy,
        email=org.email,
        phone=org.phone,
        website=org.website,
        address=org.address,
        city=org.city,
        legal_name=org.legal_name,
        tax_code=org.tax_code,
        license_number=org.license_number,
        legal_rep_name=org.legal_rep_name,
        legal_rep_position=org.legal_rep_position,
        verified_by=org.verified_by,
        open_activity_count=open_activity_count(db, org.id),
        volunteer_hours=_volunteer_hours(db, org.id),
    )


def list_organizations(
    db: Session,
    *,
    search: str | None,
    state: str,
    legal_status: str,
    visibility: str,
    limit: int,
    offset: int,
) -> PlatformOrganizationPage:
    query = select(Organization, User).join(User, User.id == Organization.owner_id)
    if state == "active":
        query = query.where(
            Organization.deleted_at.is_(None), Organization.status == ACTIVE
        )
    elif state == "suspended":
        query = query.where(
            Organization.deleted_at.is_(None), Organization.status == "suspended"
        )
    elif state == "deleted":
        query = query.where(Organization.deleted_at.is_not(None))
    if legal_status != "all":
        query = query.where(Organization.legal_status == legal_status)
    if visibility == "hidden":
        query = query.where(
            Organization.platform_hidden.is_(True)
            | Organization.listed_publicly.is_(False)
        )
    elif visibility == "public":
        query = query.where(
            Organization.platform_hidden.is_(False),
            Organization.listed_publicly.is_(True),
        )
    if search:
        like = f"%{search}%"
        query = query.where(
            Organization.name.ilike(like)
            | Organization.slug.ilike(like)
            | User.full_name.ilike(like)
            | User.email.ilike(like)
        )
    query = query.order_by(Organization.created_at.desc(), Organization.id)
    rows = db.execute(query.limit(limit + 1).offset(offset)).all()
    return PlatformOrganizationPage(
        items=[_summary(db, org, owner) for org, owner in rows[:limit]],
        next_offset=offset + limit if len(rows) > limit else None,
        total=count_rows(db, query),
    )


def stats(db: Session) -> PlatformStats:
    def count(model: Any, *where: Any) -> int:
        return db.scalar(select(func.count()).select_from(model).where(*where)) or 0

    return PlatformStats(
        organizations_total=count(Organization),
        organizations_active=count(
            Organization,
            Organization.deleted_at.is_(None),
            Organization.status == ACTIVE,
        ),
        organizations_suspended=count(
            Organization,
            Organization.deleted_at.is_(None),
            Organization.status == "suspended",
        ),
        organizations_deleted=count(Organization, Organization.deleted_at.is_not(None)),
        verification_pending=count(
            Organization,
            Organization.deleted_at.is_(None),
            Organization.legal_status == "pending",
        ),
        organizations_verified=count(
            Organization,
            Organization.deleted_at.is_(None),
            Organization.legal_status == "verified",
        ),
        organizations_hidden=count(
            Organization,
            Organization.deleted_at.is_(None),
            Organization.platform_hidden.is_(True),
        ),
        users_total=count(User, User.status != "deleted"),
        activities_total=count(Activity, Activity.deleted_at.is_(None)),
        posts_total=count(OrgPost, OrgPost.deleted_at.is_(None)),
    )


def _finish_moderation(
    db: Session,
    org: Organization,
    actor: User,
    action: str,
    ip: str | None,
    metadata: dict[str, Any],
) -> PlatformOrganizationDetail:
    write_audit(
        db,
        actor_id=actor.id,
        action=action,
        org_id=org.id,
        resource_type="organization",
        resource_id=org.id,
        ip=ip,
        metadata=metadata,
    )
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        if "organizations_tax_code_verified_uq" in str(exc.orig):
            raise api_error(
                status.HTTP_409_CONFLICT, "tax_code_verified_elsewhere"
            ) from exc
        raise
    return detail(db, org)


def set_verification(
    db: Session,
    org: Organization,
    target: str,
    note: str | None,
    actor: User,
    ip: str | None,
) -> PlatformOrganizationDetail:
    require_live(org)
    if org.legal_status == target:
        raise api_error(status.HTTP_409_CONFLICT, "verification_state_unchanged")
    if target == "verified" and not (
        org.legal_name and (org.tax_code or org.license_number)
    ):
        raise api_error(status.HTTP_409_CONFLICT, "legal_details_incomplete")
    previous = org.legal_status
    org.legal_status = target
    if target == "verified":
        org.verified_at = datetime.now(UTC)
        org.verified_by = actor.id
        notify(db, org.owner_id, "organization_verified", organization_data(org))
    else:
        org.verified_at = None
        org.verified_by = None
        if previous == "verified":
            notify(
                db,
                org.owner_id,
                "organization_verification_revoked",
                {**organization_data(org), "note": note or ""},
            )
        elif previous == "pending" and target == "none":
            notify(
                db,
                org.owner_id,
                "organization_verification_rejected",
                {**organization_data(org), "note": note or ""},
            )
    return _finish_moderation(
        db,
        org,
        actor,
        "platform.organization.verification",
        ip,
        {"from": previous, "to": target, "note": note},
    )


def set_suspended(
    db: Session,
    org: Organization,
    suspended: bool,
    text: str | None,
    actor: User,
    ip: str | None,
) -> PlatformOrganizationDetail:
    require_live(org)
    if suspended and org.status == "suspended":
        raise api_error(status.HTTP_409_CONFLICT, "organization_already_suspended")
    if not suspended and org.status != "suspended":
        raise api_error(status.HTTP_409_CONFLICT, "organization_not_suspended")
    org.status = "suspended" if suspended else ACTIVE
    if suspended:
        member_ids = db.scalars(
            select(OrganizationMember.user_id).where(
                OrganizationMember.org_id == org.id,
                OrganizationMember.status == ACTIVE,
            )
        ).all()
        for user_id in member_ids:
            lose_membership(db, org.id, user_id)
        notify(
            db,
            org.owner_id,
            "organization_suspended",
            {**organization_data(org), "reason": text or ""},
        )
        action = "platform.organization.suspend"
        metadata: dict[str, Any] = {"reason": text}
    else:
        notify(db, org.owner_id, "organization_reinstated", organization_data(org))
        action = "platform.organization.unsuspend"
        metadata = {"note": text}
    return _finish_moderation(db, org, actor, action, ip, metadata)


def set_platform_hidden(
    db: Session,
    org: Organization,
    hidden: bool,
    text: str | None,
    actor: User,
    ip: str | None,
) -> PlatformOrganizationDetail:
    require_live(org)
    if org.platform_hidden == hidden:
        code = "organization_already_hidden" if hidden else "organization_not_hidden"
        raise api_error(status.HTTP_409_CONFLICT, code)
    org.platform_hidden = hidden
    if hidden:
        notify(
            db,
            org.owner_id,
            "organization_hidden",
            {**organization_data(org), "reason": text or ""},
        )
        action = "platform.organization.hide"
        metadata: dict[str, Any] = {"reason": text}
    else:
        notify(db, org.owner_id, "organization_unhidden", organization_data(org))
        action = "platform.organization.unhide"
        metadata = {"note": text}
    return _finish_moderation(db, org, actor, action, ip, metadata)
