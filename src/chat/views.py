"""Turning message rows into response bodies with a fixed number of queries per list."""

import uuid
from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.chat.attachments import attachments_for
from src.chat.crypto import open_or_none
from src.chat.schemas import MessageResponse, ReactionCount, ReplyPreview
from src.models.auth import User
from src.models.chat import OrgRoomMessage, OrgRoomPin, OrgRoomReaction
from src.models.organizations import Organization
from src.organizations.role_schemas import MemberRoleBadge
from src.organizations.roles import member_role_badges


def top_role(
    badges: dict[uuid.UUID, list[MemberRoleBadge]],
    author_id: uuid.UUID,
    owner_id: uuid.UUID | None,
) -> MemberRoleBadge | None:
    """The badge beside an author: the owner gets none, others get their highest role."""
    if author_id == owner_id:
        return None
    found = badges.get(author_id) or []
    return found[0] if found else None


def message_responses(
    db: Session,
    messages: list[OrgRoomMessage],
    viewer_id: uuid.UUID | None,
    org_id: uuid.UUID,
) -> list[MessageResponse]:
    """The viewer only changes the "mine" flags and nothing else, so events can omit it.

    Every message of one call sits in the same room, so they share the organization:
    the owner lookup and the role badges are one batch for the whole list.
    """
    if not messages:
        return []
    ids = [message.message_id for message in messages]
    author_ids = list({message.author_id for message in messages})
    owner_id = db.scalar(select(Organization.owner_id).where(Organization.id == org_id))
    badges = member_role_badges(db, org_id, author_ids)
    authors = dict(
        db.execute(
            select(User.id, User.full_name).where(
                User.id.in_({message.author_id for message in messages})
            )
        ).all()
    )
    reactions: dict[uuid.UUID, list[ReactionCount]] = defaultdict(list)
    mine: set[tuple[uuid.UUID, str]] = set()
    counts = db.execute(
        select(OrgRoomReaction.message_id, OrgRoomReaction.emoji, func.count())
        .where(OrgRoomReaction.message_id.in_(ids))
        .group_by(OrgRoomReaction.message_id, OrgRoomReaction.emoji)
        .order_by(OrgRoomReaction.emoji)
    ).all()
    if viewer_id is not None:
        mine = set(
            db.execute(
                select(OrgRoomReaction.message_id, OrgRoomReaction.emoji).where(
                    OrgRoomReaction.message_id.in_(ids),
                    OrgRoomReaction.user_id == viewer_id,
                )
            ).all()
        )
    for message_id, emoji, count in counts:
        reactions[message_id].append(
            ReactionCount(emoji=emoji, count=count, mine=(message_id, emoji) in mine)
        )
    files = attachments_for(db, ids)
    pinned = set(
        db.scalars(
            select(OrgRoomPin.message_id).where(OrgRoomPin.message_id.in_(ids))
        ).all()
    )
    # None marks text that no configured key opens; the row stays as it is.
    bodies = {m.message_id: open_or_none(m.body, m.message_id) for m in messages}
    return [
        MessageResponse(
            id=message.message_id,
            room_id=message.room_id,
            author_id=message.author_id,
            author_name=authors.get(message.author_id, ""),
            author_is_owner=message.author_id == owner_id,
            author_role=top_role(badges, message.author_id, owner_id),
            body=bodies[message.message_id] or "",
            unreadable=bodies[message.message_id] is None,
            attachments=files.get(message.message_id, []),
            reply_to=_reply(message),
            reactions=reactions[message.message_id],
            pinned=message.message_id in pinned,
            edited_at=message.edited_at,
            created_at=message.created_at,
        )
        for message in messages
    ]


def _reply(message: OrgRoomMessage) -> ReplyPreview | None:
    if message.reply_to_id is None:
        return None
    body: str | None = ""
    if message.reply_to_body is not None:
        body = open_or_none(message.reply_to_body, message.reply_to_id)
    return ReplyPreview(
        id=message.reply_to_id,
        author_name=message.reply_to_author or "",
        body=body or "",
        unreadable=body is None,
    )
