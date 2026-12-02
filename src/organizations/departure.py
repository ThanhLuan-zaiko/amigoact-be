"""What happens around a member who leaves or is removed, besides the row change."""

import uuid

from sqlalchemy.orm import Session

from src.models.auth import User
from src.models.organizations import Organization
from src.notifications.events import notify, organization_data
from src.organizations import signals
from src.organizations.access import staff_user_ids
from src.organizations.notices import ORGANIZATION_REMOVED, tell
from src.organizations.permissions import MEMBERS_REMOVE


def member_gone(
    db: Session,
    org: Organization,
    user_id: uuid.UUID,
    *,
    removed: bool,
    reason: str | None = None,
) -> None:
    """Cut the person's live topics, update open pages, and tell who needs to know.

    Call after the roles are cleared, so a leaving admin is not told about themself.
    """
    signals.lose_membership(db, org.id, user_id)
    signals.members_changed(db, org.id)
    signals.membership_changed(db, org.id, user_id)
    if removed:
        tell(db, org, ORGANIZATION_REMOVED, [user_id], reason)
        data = {**organization_data(org), "reason": reason or ""}
        notify(db, user_id, "membership_removed", data)
        return
    member = db.get(User, user_id)
    data = {
        **organization_data(org),
        "organization_id": str(org.id),
        "member_id": str(user_id),
        "member_name": member.full_name if member else None,
    }
    managers = {org.owner_id, *staff_user_ids(db, org.id, MEMBERS_REMOVE)} - {user_id}
    for manager_id in sorted(managers):
        notify(db, manager_id, "member_left", data)
