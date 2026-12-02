"""Live signals about posts and their comments.

post_gone runs before the commit. The others run after it, because the post
services commit on their own. Events are signals only; pages fetch again.
"""

import uuid

from sqlalchemy.orm import Session

from src.models.organizations import Organization
from src.models.posts import OrgPost
from src.realtime import bus
from src.realtime.names import org_topic, post_topic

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


def post_changed(post_id: uuid.UUID, org_id: uuid.UUID) -> None:
    """A post was written, edited, pinned, shown, or moved in or out of the trash.

    The organization signal carries no post id, so a draft stays unseen.
    """
    bus.publish(post_topic(post_id), {"type": "post.changed", "post_id": str(post_id)})
    posts_listed(org_id)


def posts_listed(org_id: uuid.UUID) -> None:
    """The organization's post lists (feed, drafts, trash) reload."""
    bus.publish(org_topic(org_id), {"type": "posts.changed", "org_id": str(org_id)})


def comments_changed(post_id: uuid.UUID) -> None:
    """A comment was added, edited, deleted, restored, liked, or unliked."""
    bus.publish(
        post_topic(post_id), {"type": "comments.changed", "post_id": str(post_id)}
    )
