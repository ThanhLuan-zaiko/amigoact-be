"""The owner's side of legal verification.

Only a platform administrator verifies an organization. The owner fills in the
legal details, asks for a review (none -> pending), and may withdraw the request
(pending -> none). Changing a legal identifier of a verified organization sends
it back to pending, so a verified badge never covers details nobody checked.
"""

import uuid
from typing import Any

from fastapi import status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from src.auth.errors import api_error
from src.models.organizations import Organization
from src.platform_admin.audit import write_audit
from src.platform_admin.signals import platform_changed

LEGAL_IDENTITY = ("legal_name", "tax_code", "license_number")


def legal_details_complete(org: Organization) -> bool:
    return bool(org.legal_name and (org.tax_code or org.license_number))


def _normalized(value: Any) -> str:
    return (value or "").strip() if isinstance(value, str) else ""


def _audit(
    db: Session,
    org: Organization,
    actor_id: uuid.UUID,
    action: str,
    ip: str | None,
    metadata: dict[str, Any] | None = None,
) -> None:
    write_audit(
        db,
        actor_id=actor_id,
        action=action,
        org_id=org.id,
        resource_type="organization",
        resource_id=org.id,
        ip=ip,
        metadata=metadata,
    )
    # The platform verification queue changed.
    platform_changed(db, "organization", org.id)


def reset_if_identity_changes(
    db: Session,
    org: Organization,
    payload: BaseModel,
    actor_id: uuid.UUID,
    ip: str | None,
) -> bool:
    """Call before the update is applied. Joins the caller's transaction."""
    if org.legal_status != "verified":
        return False
    changed = [
        name
        for name in LEGAL_IDENTITY
        if name in payload.model_fields_set
        and _normalized(getattr(payload, name)) != _normalized(getattr(org, name))
    ]
    if not changed:
        return False
    org.legal_status = "pending"
    org.verified_at = None
    org.verified_by = None
    _audit(
        db, org, actor_id, "organization.verification.reset", ip, {"fields": changed}
    )
    return True


def request_verification(
    db: Session, org: Organization, actor_id: uuid.UUID, ip: str | None
) -> None:
    if org.legal_status == "verified":
        raise api_error(status.HTTP_409_CONFLICT, "organization_already_verified")
    if org.legal_status == "pending":
        raise api_error(status.HTTP_409_CONFLICT, "verification_already_requested")
    if not legal_details_complete(org):
        raise api_error(status.HTTP_409_CONFLICT, "legal_details_incomplete")
    org.legal_status = "pending"
    _audit(db, org, actor_id, "organization.verification.request", ip)
    db.commit()


def withdraw_verification_request(
    db: Session, org: Organization, actor_id: uuid.UUID, ip: str | None
) -> None:
    if org.legal_status != "pending":
        raise api_error(status.HTTP_409_CONFLICT, "verification_not_requested")
    org.legal_status = "none"
    _audit(db, org, actor_id, "organization.verification.withdraw", ip)
    db.commit()
