"""One moderation action on several organizations at once.

Each organization goes through the same service call as a single action, in
its own transaction, with its own audit row and owner notification. One that
fails (already hidden, deleted, missing legal details) is reported and the
rest still go through. A summary row records the batch itself.
"""

import uuid
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from src.auth.errors import api_error
from src.models.auth import User
from src.platform_admin import service
from src.platform_admin.access import PlatformAccess
from src.platform_admin.audit import write_audit
from src.platform_admin.bulk_schemas import (
    BulkItemResult,
    BulkModerationRequest,
    BulkModerationResult,
)
from src.platform_admin.permissions import (
    ORGANIZATIONS_HIDE,
    ORGANIZATIONS_SUSPEND,
    ORGANIZATIONS_VERIFY,
)
from src.validation import validation_failure

PERMISSION = {
    "verify": ORGANIZATIONS_VERIFY,
    "reject": ORGANIZATIONS_VERIFY,
    "suspend": ORGANIZATIONS_SUSPEND,
    "unsuspend": ORGANIZATIONS_SUSPEND,
    "hide": ORGANIZATIONS_HIDE,
    "unhide": ORGANIZATIONS_HIDE,
}
# Actions the owner must be told a reason for, like the single routes.
NEEDS_REASON = frozenset({"suspend", "hide"})
MIN_REASON = 5


def reason_error(action: str, text: str | None) -> str | None:
    if action in NEEDS_REASON and len((text or "").strip()) < MIN_REASON:
        return "string_too_short"
    return None


def error_code(exc: HTTPException) -> str:
    return exc.detail if isinstance(exc.detail, str) else "validation_error"


def _apply(
    db: Session,
    org_id: uuid.UUID,
    action: str,
    text: str | None,
    actor: User,
    ip: str | None,
) -> None:
    org = service.load_organization(db, org_id)
    if action == "verify":
        service.set_verification(db, org, "verified", text, actor, ip)
    elif action == "reject":
        if org.legal_status != "pending":
            raise api_error(status.HTTP_409_CONFLICT, "verification_not_requested")
        service.set_verification(db, org, "none", text, actor, ip)
    elif action in ("suspend", "unsuspend"):
        service.set_suspended(db, org, action == "suspend", text, actor, ip)
    else:
        service.set_platform_hidden(db, org, action == "hide", text, actor, ip)


def bulk_moderate(
    db: Session,
    payload: BulkModerationRequest,
    access: PlatformAccess,
    actor: User,
    ip: str | None,
) -> BulkModerationResult:
    if not access.has(PERMISSION[payload.action]):
        raise api_error(status.HTTP_403_FORBIDDEN, "platform_forbidden")
    problem = reason_error(payload.action, payload.reason)
    if problem:
        raise validation_failure({"reason": problem})
    text = payload.reason.strip() if payload.reason else None
    results: list[BulkItemResult] = []
    for org_id in dict.fromkeys(payload.org_ids):
        try:
            _apply(db, org_id, payload.action, text, actor, ip)
            results.append(BulkItemResult(org_id=org_id, ok=True))
        except HTTPException as exc:
            db.rollback()
            results.append(
                BulkItemResult(org_id=org_id, ok=False, code=error_code(exc))
            )
    succeeded = sum(1 for item in results if item.ok)
    metadata: dict[str, Any] = {
        "action": payload.action,
        "requested": len(results),
        "succeeded": succeeded,
        "reason": text,
    }
    write_audit(
        db,
        actor_id=actor.id,
        action="platform.organization.bulk",
        resource_type="organization",
        ip=ip,
        metadata=metadata,
    )
    db.commit()
    return BulkModerationResult(
        results=results, succeeded=succeeded, failed=len(results) - succeeded
    )
