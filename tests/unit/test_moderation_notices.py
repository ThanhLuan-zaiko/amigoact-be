"""Unit tests for the moderation notices: who hears them and what they carry."""

import uuid
from typing import Any, cast

import anyio
import pytest
from fastapi import HTTPException
from sqlalchemy.orm import Session
from starlette.websockets import WebSocket

from src.organizations.notices import ORGANIZATION_DEMOTED, organization_notice_event
from src.posts.signals import POST_DELETED, post_gone_event
from src.realtime import bus
from src.realtime.hub import SKIP, Hub
from src.realtime.names import POST, parse_topic, post_topic
from src.validation import require_reason


class FakeSocket:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_json(self, body: dict[str, Any]) -> None:
        self.sent.append(body)


def test_post_topics_round_trip() -> None:
    post_id = uuid.uuid7()
    assert parse_topic(post_topic(post_id)) == (POST, post_id)


def test_a_skipped_person_does_not_hear_the_event_and_the_key_is_gone() -> None:
    hub = Hub()
    actor, viewer = FakeSocket(), FakeSocket()
    actor_id, viewer_id = uuid.uuid7(), uuid.uuid7()
    hub.register(cast(WebSocket, actor), actor_id)
    hub.register(cast(WebSocket, viewer), viewer_id)
    topic = post_topic(uuid.uuid7())
    hub.subscribe(topic, cast(WebSocket, actor))
    hub.subscribe(topic, cast(WebSocket, viewer))

    anyio.run(hub.broadcast, topic, {"type": "post.hidden", SKIP: str(actor_id)})

    assert actor.sent == []
    assert viewer.sent == [{"type": "post.hidden", "topic": topic}]


def test_emit_names_the_person_to_skip(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(bus, "deliver_event", lambda t, b: calls.append((t, b)))
    monkeypatch.setattr(bus.runtime, "engine", None)
    db = Session()
    actor_id = uuid.uuid7()

    bus.emit(db, "post:x", {"type": "post.hidden"}, skip_user=actor_id)
    bus.emit(db, "post:x", {"type": "post.deleted"})
    bus._deliver_queue(db)

    assert calls == [
        ("post:x", {"type": "post.hidden", SKIP: str(actor_id)}),
        ("post:x", {"type": "post.deleted"}),
    ]


def test_a_missing_reason_is_a_validation_error() -> None:
    with pytest.raises(HTTPException) as caught:
        require_reason(None)
    assert caught.value.status_code == 422
    assert caught.value.detail == [
        {"type": "missing", "loc": ["body", "reason"], "msg": "missing"}
    ]
    assert require_reason("Ly do du dai") == "Ly do du dai"


def test_notice_bodies_carry_what_the_page_needs() -> None:
    org_id = uuid.uuid7()
    assert organization_notice_event(
        ORGANIZATION_DEMOTED, org_id, "clb-a", "CLB A", "Ly do"
    ) == {
        "type": "organization.demoted",
        "org_id": str(org_id),
        "slug": "clb-a",
        "name": "CLB A",
        "reason": "Ly do",
    }

    class Post:
        post_id = uuid.uuid7()

    class Org:
        id = org_id
        slug = "clb-a"

    body = post_gone_event(POST_DELETED, cast(Any, Post), cast(Any, Org), "Spam")
    assert body == {
        "type": "post.deleted",
        "post_id": str(Post.post_id),
        "org_id": str(org_id),
        "slug": "clb-a",
        "reason": "Spam",
    }
