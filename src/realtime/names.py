"""Topic names. Pure, so any module can import them without a cycle."""

import uuid

USER = "user"
ORG = "org"
MANAGERS = "org-managers"
ROOM = "room"
PLATFORM = "platform"
POST = "post"
ACTIVITY = "activity"
KINDS = (USER, ORG, MANAGERS, ROOM, PLATFORM, POST, ACTIVITY)
# The platform team shares one topic. Topics carry an id, so it uses the nil UUID.
PLATFORM_ID = uuid.UUID(int=0)


def user_topic(user_id: uuid.UUID) -> str:
    """Every socket of one person. It is joined on connect, never by subscribing."""
    return f"{USER}:{user_id}"


def org_topic(org_id: uuid.UUID) -> str:
    """Active members of an organization: the member list and what they all see."""
    return f"{ORG}:{org_id}"


def managers_topic(org_id: uuid.UUID) -> str:
    """The owner and admins: applications and other review work."""
    return f"{MANAGERS}:{org_id}"


def room_topic(room_id: uuid.UUID) -> str:
    """A chat room: the organization room, a channel, or a direct message."""
    return f"{ROOM}:{room_id}"


def post_topic(post_id: uuid.UUID) -> str:
    """Whoever has a post open: told when a moderator hides or deletes it."""
    return f"{POST}:{post_id}"


def activity_topic(activity_id: uuid.UUID) -> str:
    """Whoever has an activity open: seats, shifts, registrations, and status."""
    return f"{ACTIVITY}:{activity_id}"


def platform_topic() -> str:
    """Everyone with a platform permission: moderation queues and totals."""
    return f"{PLATFORM}:{PLATFORM_ID}"


def parse_topic(topic: object) -> tuple[str, uuid.UUID] | None:
    if not isinstance(topic, str) or len(topic) > 64:
        return None
    kind, _, raw_id = topic.partition(":")
    if kind not in KINDS:
        return None
    try:
        return kind, uuid.UUID(raw_id)
    except ValueError:
        return None
