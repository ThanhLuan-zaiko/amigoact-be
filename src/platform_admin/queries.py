"""Read-only queries of the platform center: the organization list and totals."""

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.models.activities import Activity
from src.models.auth import User
from src.models.organizations import Organization, OrganizationMember
from src.models.posts import OrgPost
from src.pagination import count_rows
from src.platform_admin.schemas import (
    PlatformOrganizationPage,
    PlatformOrganizationSummary,
    PlatformStats,
)

ACTIVE = "active"


@dataclass(frozen=True)
class OrgCounts:
    members: dict[uuid.UUID, int]
    activities: dict[uuid.UUID, int]


def org_counts(db: Session, org_ids: list[uuid.UUID]) -> OrgCounts:
    """Member and activity counts of a page of organizations in two queries."""
    if not org_ids:
        return OrgCounts({}, {})
    members = db.execute(
        select(OrganizationMember.org_id, func.count())
        .where(
            OrganizationMember.org_id.in_(org_ids),
            OrganizationMember.status == ACTIVE,
        )
        .group_by(OrganizationMember.org_id)
    ).all()
    # Same rule as the public organization page: published, not deleted.
    activities = db.execute(
        select(Activity.org_id, func.count())
        .where(
            Activity.org_id.in_(org_ids),
            Activity.deleted_at.is_(None),
            Activity.status != "draft",
        )
        .group_by(Activity.org_id)
    ).all()
    return OrgCounts(
        members={org_id: count for org_id, count in members},
        activities={org_id: count for org_id, count in activities},
    )


def summary(
    org: Organization, owner: User | None, counts: OrgCounts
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
        member_count=counts.members.get(org.id, 0),
        activity_count=counts.activities.get(org.id, 0),
        created_at=org.created_at,
        verified_at=org.verified_at,
        deleted_at=org.deleted_at,
    )


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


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
    # "hidden" is the platform's decision, "unlisted" the owner's own choice.
    if visibility == "hidden":
        query = query.where(Organization.platform_hidden.is_(True))
    elif visibility == "unlisted":
        query = query.where(
            Organization.platform_hidden.is_(False),
            Organization.listed_publicly.is_(False),
        )
    elif visibility == "public":
        query = query.where(
            Organization.platform_hidden.is_(False),
            Organization.listed_publicly.is_(True),
        )
    if search:
        like = f"%{_escape_like(search)}%"
        query = query.where(
            Organization.name.ilike(like, escape="\\")
            | Organization.slug.ilike(like, escape="\\")
            | User.full_name.ilike(like, escape="\\")
            | User.email.ilike(like, escape="\\")
        )
    query = query.order_by(Organization.created_at.desc(), Organization.id)
    rows = db.execute(query.limit(limit + 1).offset(offset)).all()
    page = rows[:limit]
    counts = org_counts(db, [org.id for org, _owner in page])
    return PlatformOrganizationPage(
        items=[summary(org, owner, counts) for org, owner in page],
        next_offset=offset + limit if len(rows) > limit else None,
        total=count_rows(db, query),
    )


def stats(db: Session) -> PlatformStats:
    def count(model: Any, *where: Any) -> int:
        return db.scalar(select(func.count()).select_from(model).where(*where)) or 0

    live = Organization.deleted_at.is_(None)
    return PlatformStats(
        organizations_total=count(Organization),
        organizations_active=count(Organization, live, Organization.status == ACTIVE),
        organizations_suspended=count(
            Organization, live, Organization.status == "suspended"
        ),
        organizations_deleted=count(Organization, Organization.deleted_at.is_not(None)),
        verification_pending=count(
            Organization, live, Organization.legal_status == "pending"
        ),
        organizations_verified=count(
            Organization, live, Organization.legal_status == "verified"
        ),
        organizations_hidden=count(
            Organization, live, Organization.platform_hidden.is_(True)
        ),
        organizations_unlisted=count(
            Organization,
            live,
            Organization.platform_hidden.is_(False),
            Organization.listed_publicly.is_(False),
        ),
        users_total=count(User, User.status != "deleted"),
        activities_total=count(Activity, Activity.deleted_at.is_(None)),
        posts_total=count(OrgPost, OrgPost.deleted_at.is_(None)),
    )
