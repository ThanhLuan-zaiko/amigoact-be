"""Owner and admin actions on one member: changing their coarse role, removing them."""

import uuid

from fastapi import status
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from src.auth.errors import api_error
from src.models.organizations import Organization, Role, UserRole
from src.organizations import notices, signals
from src.organizations.access import ADMIN_ROLE_CODE, get_access
from src.organizations.departure import member_gone
from src.organizations.membership import REVOKED, _active_member, _clear_roles


def set_member_role(
    db: Session,
    org: Organization,
    actor_id: uuid.UUID,
    user_id: uuid.UUID,
    role: str,
    reason: str | None = None,
) -> None:
    if org.owner_id == user_id:
        raise api_error(status.HTTP_409_CONFLICT, "owner_role_locked")
    _active_member(db, org.id, user_id)
    if role == "member":
        if get_access(db, org, user_id).can_manage:
            notices.demoted(db, org, user_id, reason)
        _clear_roles(db, org.id, user_id)
        signals.lose_manager_role(db, org.id, user_id)
    else:
        admin_role_id = db.scalar(
            select(Role.id).where(Role.org_id == org.id, Role.code == ADMIN_ROLE_CODE)
        )
        if admin_role_id is None:
            # The owner deleted the Admin role, so there is nothing to hand out.
            raise api_error(status.HTTP_404_NOT_FOUND, "role_not_found")
        db.execute(
            insert(UserRole)
            .values(
                org_id=org.id,
                user_id=user_id,
                role_id=admin_role_id,
                granted_by=actor_id,
            )
            .on_conflict_do_nothing()
        )
    signals.members_changed(db, org.id)
    signals.membership_changed(db, org.id, user_id)
    db.commit()


def remove_member(
    db: Session,
    org: Organization,
    actor_id: uuid.UUID,
    user_id: uuid.UUID,
    reason: str,
) -> None:
    """Nobody removes the owner, or a member whose top role is not below their own."""
    if org.owner_id == user_id:
        raise api_error(status.HTTP_409_CONFLICT, "owner_cannot_be_removed")
    if actor_id == user_id:
        raise api_error(status.HTTP_409_CONFLICT, "cannot_remove_self")
    outranked = (
        get_access(db, org, user_id).top_position
        >= get_access(db, org, actor_id).top_position
    )
    if org.owner_id != actor_id and outranked:
        raise api_error(status.HTTP_403_FORBIDDEN, "organization_forbidden")
    member = _active_member(db, org.id, user_id)
    member.status = REVOKED
    _clear_roles(db, org.id, user_id)
    member_gone(db, org, user_id, removed=True, reason=reason)
    db.commit()
