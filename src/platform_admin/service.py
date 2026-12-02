"""Organization moderation and platform totals."""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

from fastapi import status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.auth.errors import api_error
from src.models.auth import User
from src.models.organizations import Organization, OrganizationMember
from src.notifications.events import notify, organization_data
from src.organizations.notices import (
    ORGANIZATION_HIDDEN,
    ORGANIZATION_SUSPENDED,
    tell,
)
from src.organizations.open_activities import open_activity_count
from src.organizations.service import _volunteer_hours
from src.organizations.signals import lose_membership
from src.platform_admin import queries
from src.platform_admin.audit import write_audit
from src.platform_admin.legal import legal_checklist, open_report_count
from src.platform_admin.schemas import PlatformOrganizationDetail
from src.platform_admin.signals import platform_changed

ACTIVE = "active"


def load_organization(db: Session, org_id: uuid.UUID) -> Organization:
    org = db.get(Organization, org_id)
    if org is None:
        raise api_error(status.HTTP_404_NOT_FOUND, "organization_not_found")
    return org


def require_live(org: Organization) -> None:
    if org.deleted_at is not None:
        raise api_error(status.HTTP_409_CONFLICT, "organization_deleted")


def detail(db: Session, org: Organization) -> PlatformOrganizationDetail:
    owner = db.get(User, org.owner_id)
    verifier = db.get(User, org.verified_by) if org.verified_by else None
    counts = queries.org_counts(db, [org.id])
    return PlatformOrganizationDetail(
        **queries.summary(org, owner, counts).model_dump(),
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
        verified_by_name=verifier.full_name if verifier else None,
        legal_checklist=legal_checklist(db, org),
        open_reports=open_report_count(db, org),
        open_activity_count=open_activity_count(db, org.id),
        volunteer_hours=_volunteer_hours(db, org.id),
    )


@contextmanager
def _tax_code_conflict(db: Session) -> Iterator[None]:
    """Turn the verified tax code constraint into a stable error code."""
    try:
        yield
    except IntegrityError as exc:
        db.rollback()
        if "organizations_tax_code_verified_uq" in str(exc.orig):
            raise api_error(
                status.HTTP_409_CONFLICT, "tax_code_verified_elsewhere"
            ) from exc
        raise


def _finish_moderation(
    db: Session,
    org: Organization,
    actor: User,
    action: str,
    ip: str | None,
    metadata: dict[str, Any],
) -> PlatformOrganizationDetail:
    platform_changed(db, "organization", org.id)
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
    with _tax_code_conflict(db):
        db.commit()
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
        # notify queries the database, and its autoflush would raise the
        # constraint outside any handler, so flush here first.
        with _tax_code_conflict(db):
            db.flush()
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


def _active_member_ids(db: Session, org: Organization) -> list[uuid.UUID]:
    return list(
        db.scalars(
            select(OrganizationMember.user_id).where(
                OrganizationMember.org_id == org.id,
                OrganizationMember.status == ACTIVE,
            )
        ).all()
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
        member_ids = _active_member_ids(db, org)
        tell(db, org, ORGANIZATION_SUSPENDED, {*member_ids, org.owner_id}, text)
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
        members = _active_member_ids(db, org)
        tell(db, org, ORGANIZATION_HIDDEN, {*members, org.owner_id}, text)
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
