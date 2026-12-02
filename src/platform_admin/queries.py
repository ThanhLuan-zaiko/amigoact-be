"""Read-only queries of the platform center: the organization list and totals."""

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from src.models.activities import Activity
from src.models.auth import User
from src.models.organizations import Organization, OrganizationMember
from src.models.platform import ContentReport
from src.models.posts import OrgPost
from src.pagination import count_rows
from src.platform_admin.schemas import (
    PlatformOrganizationPage,
    PlatformOrganizationSummary,
    PlatformStats,
)

ACTIVE = "active"
VIETNAM = timedelta(hours=7)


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


@dataclass(frozen=True)
class OrgFilters:
    search: str | None = None
    state: str = "all"
    legal_status: str = "all"
    visibility: str = "all"
    org_type: str = "all"
    created_from: date | None = None
    created_to: date | None = None
    sort: str = "created_at"
    direction: str = "desc"


def vietnam_day_start(day: date) -> datetime:
    """The UTC instant where a Vietnam calendar day begins."""
    return datetime.combine(day, time.min, tzinfo=UTC) - VIETNAM


def _count_of(model: Any, *where: Any) -> Any:
    return (
        select(func.count())
        .select_from(model)
        .where(*where)
        .correlate(Organization)
        .scalar_subquery()
    )


def _sort_column(key: str) -> Any:
    if key == "name":
        return func.lower(Organization.name)
    if key == "member_count":
        return _count_of(
            OrganizationMember,
            OrganizationMember.org_id == Organization.id,
            OrganizationMember.status == ACTIVE,
        )
    if key == "activity_count":
        return _count_of(
            Activity,
            Activity.org_id == Organization.id,
            Activity.deleted_at.is_(None),
            Activity.status != "draft",
        )
    if key == "verified_at":
        return Organization.verified_at
    return Organization.created_at


def filtered_query(filters: OrgFilters) -> Select[Organization, User]:
    """Organizations with their owner, filtered and sorted, before paging."""
    query = select(Organization, User).join(User, User.id == Organization.owner_id)
    live = Organization.deleted_at.is_(None)
    if filters.state == "active":
        query = query.where(live, Organization.status == ACTIVE)
    elif filters.state == "suspended":
        query = query.where(live, Organization.status == "suspended")
    elif filters.state == "deleted":
        query = query.where(Organization.deleted_at.is_not(None))
    if filters.legal_status != "all":
        query = query.where(Organization.legal_status == filters.legal_status)
    if filters.org_type != "all":
        query = query.where(Organization.org_type == filters.org_type)
    # "hidden" is the platform's decision, "unlisted" the owner's own choice.
    hidden = Organization.platform_hidden.is_(True)
    listed = Organization.listed_publicly.is_(True)
    if filters.visibility == "hidden":
        query = query.where(hidden)
    elif filters.visibility == "unlisted":
        query = query.where(~hidden, ~listed)
    elif filters.visibility == "public":
        query = query.where(~hidden, listed)
    if filters.created_from:
        start = vietnam_day_start(filters.created_from)
        query = query.where(Organization.created_at >= start)
    if filters.created_to:
        end = vietnam_day_start(filters.created_to + timedelta(days=1))
        query = query.where(Organization.created_at < end)
    if filters.search:
        like = f"%{_escape_like(filters.search)}%"
        query = query.where(
            Organization.name.ilike(like, escape="\\")
            | Organization.slug.ilike(like, escape="\\")
            | User.full_name.ilike(like, escape="\\")
            | User.email.ilike(like, escape="\\")
        )
    column = _sort_column(filters.sort)
    ordered = column.asc() if filters.direction == "asc" else column.desc()
    return query.order_by(ordered.nulls_last(), Organization.id)


def list_organizations(
    db: Session, filters: OrgFilters, *, limit: int, offset: int
) -> PlatformOrganizationPage:
    query = filtered_query(filters)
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
        users_suspended=count(User, User.status == "suspended"),
        activities_total=count(Activity, Activity.deleted_at.is_(None)),
        posts_total=count(OrgPost, OrgPost.deleted_at.is_(None)),
        reports_open=count(ContentReport, ContentReport.status == "open"),
    )
