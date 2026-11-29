"""Building the public profile. Visibility rules live here, away from the route."""

import uuid
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.models.attendance import VolunteerHourLedger
from src.models.auth import User
from src.models.organizations import Organization, OrganizationMember
from src.organizations.pictures import picture_url
from src.profiles.schemas import ProfileOrganization, PublicProfileResponse

ACTIVE_MEMBER = "active"
APPROVED_HOURS = "approved"
PUBLIC = "public"


def details_visible(user: User, viewer_id: uuid.UUID | None) -> bool:
    """The owner always sees everything; everyone else needs the public setting.
    A visitor without an account is simply never the owner."""
    return user.profile_visibility == PUBLIC or user.id == viewer_id


def total_hours(db: Session, user_id: uuid.UUID) -> Decimal:
    total = db.scalar(
        select(func.sum(VolunteerHourLedger.hours)).where(
            VolunteerHourLedger.student_id == user_id,
            VolunteerHourLedger.status == APPROVED_HOURS,
        )
    )
    return total or Decimal(0)


def activities_joined(db: Session, user_id: uuid.UUID) -> int:
    count = db.scalar(
        select(func.count(func.distinct(VolunteerHourLedger.activity_id))).where(
            VolunteerHourLedger.student_id == user_id,
            VolunteerHourLedger.status == APPROVED_HOURS,
            VolunteerHourLedger.activity_id.isnot(None),
        )
    )
    return count or 0


def membership_organizations(
    db: Session, user_id: uuid.UUID
) -> list[ProfileOrganization]:
    """Active memberships of live organizations, alphabetical for a stable order."""
    rows = db.execute(
        select(Organization)
        .join(OrganizationMember, OrganizationMember.org_id == Organization.id)
        .where(
            OrganizationMember.user_id == user_id,
            OrganizationMember.status == ACTIVE_MEMBER,
            Organization.deleted_at.is_(None),
        )
        .order_by(Organization.name)
    ).scalars()
    return [
        ProfileOrganization(
            slug=org.slug, name=org.name, logo_url=picture_url(org.logo_media_id)
        )
        for org in rows
    ]


def build_profile(
    db: Session, user: User, viewer_id: uuid.UUID | None
) -> PublicProfileResponse:
    visible = details_visible(user, viewer_id)
    base = PublicProfileResponse(
        id=user.id,
        full_name=user.full_name,
        avatar_url=picture_url(user.avatar_media_id),
        visibility=user.profile_visibility,
        is_self=user.id == viewer_id,
        details_visible=visible,
    )
    if not visible:
        return base
    base.bio = user.bio
    base.interests = list(user.interests or [])
    # The email is member-only even when the owner opted in: an anonymous
    # visitor would be a scraper harvesting addresses.
    if user.email_visible and viewer_id is not None:
        base.email = user.email
    base.total_hours = total_hours(db, user.id)
    base.activities_joined = activities_joined(db, user.id)
    base.organizations = membership_organizations(db, user.id)
    return base
