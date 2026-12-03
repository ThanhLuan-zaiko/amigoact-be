"""One member's contact details, profile and work in this organization.

Only people who manage members read it: the owner and any role holding a
"members.*" permission. Every member can read the member list, which stays
free of contact details.
"""

import uuid
from collections import defaultdict
from decimal import Decimal

from fastapi import status
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from src.activities.rules import ATTENDED
from src.auth.errors import api_error
from src.models.activities import Activity, ActivitySlot, Registration
from src.models.attendance import VolunteerHourLedger
from src.models.auth import User
from src.models.certificates import Certificate
from src.models.organizations import Organization, OrganizationMember
from src.organizations.access import ACTIVE, Access, permissions_by_user, resolve_role
from src.organizations.member_schemas import MemberActivity, MemberDetail, MemberStats
from src.organizations.permissions import ADMINISTRATOR, CATALOG
from src.organizations.roles import member_role_badges

MEMBERS_MODULE = "members"
HISTORY_LIMIT = 100


def can_read_profiles(access: Access) -> bool:
    """The owner holds every permission; a role needs a permission of the members
    module, such as members.remove or applications.review."""
    return ADMINISTRATOR in access.permissions or any(
        CATALOG.get(code) == MEMBERS_MODULE for code in access.permissions
    )


def require_profile_reader(access: Access) -> None:
    if not can_read_profiles(access):
        raise api_error(status.HTTP_403_FORBIDDEN, "organization_forbidden")


def hours_by_activity(
    rows: list[tuple[uuid.UUID | None, Decimal]],
) -> dict[uuid.UUID, float]:
    """Sum ledger rows per activity. Rows without an activity count only in the total."""
    totals: dict[uuid.UUID, Decimal] = defaultdict(Decimal)
    for activity_id, hours in rows:
        if activity_id is not None:
            totals[activity_id] += hours
    return {activity_id: float(total) for activity_id, total in totals.items()}


def _ledger(
    db: Session, org_id: uuid.UUID, user_id: uuid.UUID
) -> list[tuple[uuid.UUID | None, Decimal]]:
    rows = db.execute(
        select(VolunteerHourLedger.activity_id, VolunteerHourLedger.hours).where(
            VolunteerHourLedger.org_id == org_id,
            VolunteerHourLedger.student_id == user_id,
            VolunteerHourLedger.status == "approved",
        )
    ).all()
    return [(activity_id, hours) for activity_id, hours in rows]


def _certificates(
    db: Session, org_id: uuid.UUID, user_id: uuid.UUID
) -> dict[uuid.UUID, str]:
    rows = db.execute(
        select(Certificate.activity_id, Certificate.serial_no)
        .join(Activity, Activity.id == Certificate.activity_id)
        .where(
            Activity.org_id == org_id,
            Certificate.student_id == user_id,
            Certificate.status == "issued",
        )
    ).all()
    return {activity_id: serial for activity_id, serial in rows}


def _history_query(
    org_id: uuid.UUID, user_id: uuid.UUID
) -> Select[Registration, Activity, str | None]:
    return (
        select(Registration, Activity, ActivitySlot.title)
        .join(Activity, Activity.id == Registration.activity_id)
        .outerjoin(ActivitySlot, ActivitySlot.slot_id == Registration.slot_id)
        .where(
            Activity.org_id == org_id,
            Activity.deleted_at.is_(None),
            Registration.student_id == user_id,
        )
    )


def member_detail(db: Session, org: Organization, user_id: uuid.UUID) -> MemberDetail:
    member = db.get(OrganizationMember, (org.id, user_id))
    user = db.get(User, user_id)
    if member is None or member.status != ACTIVE or user is None:
        raise api_error(status.HTTP_404_NOT_FOUND, "member_not_found")
    held = permissions_by_user(db, org.id).get(user_id)
    role = resolve_role(
        is_owner=org.owner_id == user_id, is_admin=bool(held), status=member.status
    )
    ledger = _ledger(db, org.id, user_id)
    per_activity = hours_by_activity(ledger)
    certificates = _certificates(db, org.id, user_id)
    query = _history_query(org.id, user_id)
    rows = db.execute(
        query.order_by(
            Activity.start_at.desc().nulls_last(), Registration.registration_id
        ).limit(HISTORY_LIMIT)
    ).all()
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    attended = (
        db.scalar(
            select(func.count(func.distinct(Registration.activity_id)))
            .join(Activity, Activity.id == Registration.activity_id)
            .where(
                Activity.org_id == org.id,
                Activity.deleted_at.is_(None),
                Registration.student_id == user_id,
                Registration.status == ATTENDED,
            )
        )
        or 0
    )
    history = [
        MemberActivity(
            registration_id=registration.registration_id,
            activity_id=activity.id,
            activity_title=activity.title,
            activity_status=activity.status,
            start_at=activity.start_at,
            shift_title=shift_title,
            status=registration.status,
            hours=per_activity.get(activity.id, 0.0),
            certificate_serial=certificates.get(activity.id),
        )
        for registration, activity, shift_title in rows
    ]
    avatar = user.avatar_media_id
    return MemberDetail(
        user_id=user.id,
        full_name=user.full_name,
        avatar_url=f"/media/{avatar}/file" if avatar is not None else None,
        role=role or "member",
        roles=member_role_badges(db, org.id, [user_id]).get(user_id, []),
        joined_at=member.joined_at,
        email=user.email,
        phone=user.phone,
        date_of_birth=user.date_of_birth,
        gender=user.gender,
        address=user.address,
        bio=user.bio,
        interests=list(user.interests or []),
        stats=MemberStats(
            activities_attended=attended,
            hours=float(sum((hours for _, hours in ledger), Decimal(0))),
            certificates=len(certificates),
        ),
        history=history,
        history_total=total,
    )
