"""What a comment list shows beside each comment: avatar, likes, and replies.

Each lookup is one query for the whole page, so a list costs a fixed number of
queries however many comments it holds.
"""

import uuid
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.models.auth import User
from src.models.posts import PostComment, PostCommentLike


def avatar_url(media_id: uuid.UUID | None) -> str | None:
    return f"/media/{media_id}/file" if media_id is not None else None


@dataclass
class CommentStats:
    avatars: dict[uuid.UUID, str | None] = field(default_factory=dict)
    likes: dict[uuid.UUID, int] = field(default_factory=dict)
    liked: set[uuid.UUID] = field(default_factory=set)
    replies: dict[uuid.UUID, int] = field(default_factory=dict)


def comment_stats(
    db: Session, comments: list[PostComment], viewer_id: uuid.UUID | None
) -> CommentStats:
    if not comments:
        return CommentStats()
    ids = [comment.comment_id for comment in comments]
    authors = {comment.author_id for comment in comments}
    stats = CommentStats()
    for user_id, media_id in db.execute(
        select(User.id, User.avatar_media_id).where(User.id.in_(authors))
    ):
        stats.avatars[user_id] = avatar_url(media_id)
    for comment_id, count in db.execute(
        select(PostCommentLike.comment_id, func.count())
        .where(PostCommentLike.comment_id.in_(ids))
        .group_by(PostCommentLike.comment_id)
    ):
        stats.likes[comment_id] = count
    if viewer_id is not None:
        stats.liked = set(
            db.scalars(
                select(PostCommentLike.comment_id).where(
                    PostCommentLike.comment_id.in_(ids),
                    PostCommentLike.user_id == viewer_id,
                )
            )
        )
    # Deleted replies keep their place but are not counted, like the post total.
    for parent_id, count in db.execute(
        select(PostComment.parent_id, func.count())
        .where(PostComment.parent_id.in_(ids), PostComment.deleted_at.is_(None))
        .group_by(PostComment.parent_id)
    ):
        if parent_id is not None:
            stats.replies[parent_id] = count
    return stats
