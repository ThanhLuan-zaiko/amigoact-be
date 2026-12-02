"""The one rule per topic kind that decides who may listen.

It runs on every subscribe, so a topic someone cannot read looks the same as
one that does not exist. Losing access mid-connection goes through bus.revoke.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.chat.rooms import readable_by
from src.models.organizations import Organization
from src.organizations.access import get_access
from src.organizations.service import live_organization
from src.realtime.names import (
    ACTIVITY,
    ORG,
    PLATFORM,
    PLATFORM_ID,
    POST,
    ROOM,
    USER,
    parse_topic,
)


def _has_platform_access(db: Session, user_id: uuid.UUID) -> bool:
    # Imported here: platform_admin imports realtime, so a top-level import would cycle.
    from src.models.auth import User
    from src.platform_admin.access import get_platform_access

    user = db.get(User, user_id)
    return user is not None and bool(get_platform_access(db, user).permissions)


def _can_read_post(db: Session, post_id: uuid.UUID, user_id: uuid.UUID) -> bool:
    # Imported here: posts import realtime, so a top-level import would cycle.
    from fastapi import HTTPException

    from src.posts.visibility import load_visible_post

    try:
        load_visible_post(db, post_id, user_id)
    except HTTPException:
        return False
    return True


def _can_read_activity(db: Session, activity_id: uuid.UUID, user_id: uuid.UUID) -> bool:
    """The same rule as GET /activities/{id}: live activities, drafts for managers."""
    # Imported here: activities import realtime, so a top-level import would cycle.
    from fastapi import HTTPException

    from src.activities.service import can_view_activity, load_activity

    try:
        activity = load_activity(db, activity_id)
    except HTTPException:
        return False
    return can_view_activity(db, activity, user_id)


def can_listen(db: Session, topic: str, user_id: uuid.UUID) -> bool:
    parsed = parse_topic(topic)
    if parsed is None:
        return False
    kind, target = parsed
    if kind == USER:
        return target == user_id
    if kind == ROOM:
        return readable_by(db, target, user_id)
    if kind == PLATFORM:
        return target == PLATFORM_ID and _has_platform_access(db, user_id)
    if kind == POST:
        return _can_read_post(db, target, user_id)
    if kind == ACTIVITY:
        return _can_read_activity(db, target, user_id)
    org = db.scalar(
        select(Organization).where(Organization.id == target, *live_organization())
    )
    if org is None:
        return False
    access = get_access(db, org, user_id)
    if kind == ORG:
        return access.role is not None
    return access.can_manage
