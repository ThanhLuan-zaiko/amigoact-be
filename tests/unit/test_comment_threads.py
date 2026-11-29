import uuid
from datetime import UTC, datetime
from typing import cast

import pytest
from pydantic import ValidationError
from sqlalchemy.orm import Session

from src.posts.comment_stats import CommentStats, avatar_url, comment_stats
from src.posts.rules import COMMENT_LIMIT, LIKE_LIMIT
from src.posts.schemas import CommentCreate, CommentResponse

# Never touched: an empty page returns before any query.
NO_DB = cast(Session, None)


def test_reply_body_takes_an_optional_uuid7_parent() -> None:
    parent = uuid.uuid7()
    assert CommentCreate(body="Hi", parent_id=parent).parent_id == parent
    assert CommentCreate(body="Hi").parent_id is None
    with pytest.raises(ValidationError):
        CommentCreate.model_validate({"body": "Hi", "parent_id": str(uuid.uuid4())})
    with pytest.raises(ValidationError):
        CommentCreate.model_validate({"body": "Hi", "likes": 3})


def test_comment_response_defaults_to_no_likes_or_replies() -> None:
    author = uuid.uuid7()
    body = CommentResponse(
        id=uuid.uuid7(),
        body="Hi",
        author_name="A",
        author_id=author,
        can_delete=False,
        created_at=datetime(2026, 11, 16, tzinfo=UTC),
    )
    assert (body.reply_count, body.like_count, body.liked) == (0, 0, False)
    assert body.parent_id is None
    assert body.author_avatar_url is None
    assert body.author_id == author


def test_avatar_url_and_empty_stats() -> None:
    media = uuid.uuid7()
    assert avatar_url(media) == f"/media/{media}/file"
    assert avatar_url(None) is None
    assert comment_stats(NO_DB, [], None) == CommentStats()


def test_likes_allow_more_than_comments() -> None:
    assert LIKE_LIMIT > COMMENT_LIMIT
