"""Decisions about an organization that the people they touch read at once.

Each goes to the person's own topic, which no decision cuts, so it arrives even
when org topics are revoked right after. A page of the organization shows the
reason; see docs/realtime.md. Call before the commit.
"""

import uuid
from collections.abc import Iterable

from sqlalchemy.orm import Session

from src.models.organizations import Organization
from src.realtime import bus
from src.realtime.names import user_topic
from src.validation import require_reason

ORGANIZATION_SUSPENDED = "organization.suspended"
ORGANIZATION_HIDDEN = "organization.hidden"
ORGANIZATION_REMOVED = "organization.removed"
ORGANIZATION_DEMOTED = "organization.demoted"


def organization_notice_event(
    event_type: str, org_id: uuid.UUID, slug: str, name: str, reason: str | None
) -> dict[str, str | None]:
    return {
        "type": event_type,
        "org_id": str(org_id),
        "slug": slug,
        "name": name,
        "reason": reason,
    }


def tell_members(
    db: Session,
    user_ids: Iterable[uuid.UUID],
    event: dict[str, str | None],
) -> None:
    for user_id in user_ids:
        bus.emit(db, user_topic(user_id), event)


def tell(
    db: Session,
    org: Organization,
    event_type: str,
    user_ids: Iterable[uuid.UUID],
    reason: str | None,
) -> None:
    """One decision about org, told to each of user_ids."""
    event = organization_notice_event(event_type, org.id, org.slug, org.name, reason)
    tell_members(db, user_ids, event)


def demoted(
    db: Session, org: Organization, user_id: uuid.UUID, reason: str | None
) -> None:
    """A manager lost every permission. The one who did it says why."""
    tell(db, org, ORGANIZATION_DEMOTED, [user_id], require_reason(reason))
