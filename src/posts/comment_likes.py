"""Likes on comments. Liking twice or taking back a missing like changes nothing.

Anyone signed in who can read the post may like its comments; writing a comment
still needs membership. A deleted comment cannot be liked.
"""

import uuid

from fastapi import status
from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from src.auth.errors import api_error
from src.auth.rate_limit import enforce_rate_limit
from src.models.posts import OrgPost, PostComment, PostCommentLike
from src.posts.rules import LIKE_LIMIT, POST_ACTIVE, POST_WINDOW


def _check_likeable(post: OrgPost, comment: PostComment) -> None:
    if comment.deleted_at is not None:
        raise api_error(status.HTTP_404_NOT_FOUND, "comment_not_found")
    if post.status != POST_ACTIVE:
        raise api_error(status.HTTP_409_CONFLICT, "post_not_published")


def like_comment(
    db: Session, post: OrgPost, comment: PostComment, user_id: uuid.UUID
) -> None:
    _check_likeable(post, comment)
    enforce_rate_limit(db, f"comment-like:{user_id}", LIKE_LIMIT, POST_WINDOW)
    db.execute(
        insert(PostCommentLike)
        .values(comment_id=comment.comment_id, user_id=user_id)
        .on_conflict_do_nothing()
    )
    db.commit()


def unlike_comment(db: Session, comment: PostComment, user_id: uuid.UUID) -> None:
    db.execute(
        delete(PostCommentLike).where(
            PostCommentLike.comment_id == comment.comment_id,
            PostCommentLike.user_id == user_id,
        )
    )
    db.commit()
