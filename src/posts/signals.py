"""Live signals about one post. Call before the commit."""

import uuid

from sqlalchemy.orm import Session

from src.models.organizations import Organization
from src.models.posts import OrgPost
from src.realtime import bus
from src.realtime.names import post_topic

POST_HIDDEN = "post.hidden"
POST_DELETED = "post.deleted"


def post_gone_event(
    event_type: str, post: OrgPost, org: Organization, reason: str
) -> dict[str, str]:
    """What an open post page hears when a moderator hides or deletes the post."""
    return {
        "type": event_type,
        "post_id": str(post.post_id),
        "org_id": str(org.id),
        "slug": org.slug,
        "reason": reason,
    }


def post_gone(
    db: Session,
    post: OrgPost,
    org: Organization,
    event_type: str,
    reason: str,
    actor_id: uuid.UUID,
) -> None:
    """Everyone with the post open hears it, except the moderator who did it."""
    event = post_gone_event(event_type, post, org, reason)
    bus.emit(db, post_topic(post.post_id), event, skip_user=actor_id)
