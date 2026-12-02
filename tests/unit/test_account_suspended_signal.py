"""Unit tests for the signals a locked account or a suspended organization's
members hear before their topics are cut."""

import uuid
from typing import Any

import pytest
from sqlalchemy.orm import Session

from src.organizations.notices import organization_notice_event, tell_members
from src.platform_admin.signals import account_suspended, suspended_event
from src.realtime import bus
from src.realtime.names import user_topic


def test_the_event_carries_the_reason() -> None:
    assert suspended_event("Spam") == {"type": "account.suspended", "reason": "Spam"}
    assert suspended_event(None) == {"type": "account.suspended", "reason": None}


def test_the_event_goes_to_the_own_topic_before_the_revoke(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, Any, Any]] = []
    monkeypatch.setattr(bus, "deliver_event", lambda t, b: calls.append(("e", t, b)))
    monkeypatch.setattr(bus, "deliver_revoke", lambda u, t: calls.append(("r", u, t)))
    monkeypatch.setattr(bus.runtime, "engine", None)
    db = Session()
    user_id = uuid.uuid7()
    topic = user_topic(user_id)

    account_suspended(db, user_id, "Spam")
    bus.revoke(db, user_id, [topic])
    assert calls == []
    bus._deliver_queue(db)

    assert calls == [
        ("e", topic, {"type": "account.suspended", "reason": "Spam"}),
        ("r", user_id, [topic]),
    ]


def test_the_organization_event_names_the_organization_and_reason() -> None:
    org_id = uuid.uuid7()
    event = organization_notice_event(
        "organization.hidden", org_id, "clb-a", "CLB A", "Spam"
    )
    assert event == {
        "type": "organization.hidden",
        "org_id": str(org_id),
        "slug": "clb-a",
        "name": "CLB A",
        "reason": "Spam",
    }


def test_the_organization_event_goes_to_each_own_topic(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, Any]] = []
    monkeypatch.setattr(bus, "deliver_event", lambda t, b: calls.append((t, b)))
    monkeypatch.setattr(bus.runtime, "engine", None)
    db = Session()
    first, second = uuid.uuid7(), uuid.uuid7()
    event = organization_notice_event(
        "organization.suspended", uuid.uuid7(), "clb-a", "CLB A", None
    )

    tell_members(db, [first, second], event)
    bus._deliver_queue(db)

    assert calls == [(user_topic(first), event), (user_topic(second), event)]
