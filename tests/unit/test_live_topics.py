"""Topic names, visibility, and the signals of the live rollout phases."""

import uuid
from typing import Any

import pytest

from src.activities import signals as activity_signals
from src.activities.service import visible_to
from src.attendance import signals as attendance_signals
from src.certificates import signals as certificate_signals
from src.models.activities import Activity
from src.organizations import signals as org_signals
from src.posts import signals as post_signals
from src.realtime import bus
from src.realtime.coverage import ROUTES
from src.realtime.names import ACTIVITY, activity_topic, parse_topic

Sent = list[tuple[str, dict[str, Any]]]


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> Sent:
    captured: Sent = []
    monkeypatch.setattr(bus, "publish", lambda t, b: captured.append((t, b)))
    return captured


def test_activity_topics_round_trip() -> None:
    activity_id = uuid.uuid7()
    assert parse_topic(activity_topic(activity_id)) == (ACTIVITY, activity_id)


def test_drafts_are_visible_only_to_managers() -> None:
    assert visible_to(Activity(status="draft"), can_manage=True)
    assert not visible_to(Activity(status="draft"), can_manage=False)
    assert visible_to(Activity(status="published"), can_manage=False)


def test_activity_change_reaches_page_list_and_registrants(sent: Sent) -> None:
    activity_id, org_id, person = uuid.uuid7(), uuid.uuid7(), uuid.uuid7()
    activity_signals.activity_changed(activity_id, org_id, [person, person])
    assert [topic for topic, _ in sent] == [
        f"activity:{activity_id}",
        f"org:{org_id}",
        f"user:{person}",
    ]
    assert sent[1][1] == {"type": "activities.changed", "org_id": str(org_id)}


def test_no_route_waits_for_a_rollout_phase() -> None:
    assert [
        route for route, rule in ROUTES.items() if rule.startswith("pending:")
    ] == []


def test_post_change_reaches_the_post_and_the_list(sent: Sent) -> None:
    post_id, org_id = uuid.uuid7(), uuid.uuid7()
    post_signals.post_changed(post_id, org_id)
    post_signals.comments_changed(post_id)
    assert sent == [
        (f"post:{post_id}", {"type": "post.changed", "post_id": str(post_id)}),
        (f"org:{org_id}", {"type": "posts.changed", "org_id": str(org_id)}),
        (f"post:{post_id}", {"type": "comments.changed", "post_id": str(post_id)}),
    ]


def test_attendance_skips_unknown_volunteers(sent: Sent) -> None:
    activity_id, person = uuid.uuid7(), uuid.uuid7()
    attendance_signals.attendance_changed(activity_id, [None, person])
    assert [topic for topic, _ in sent] == [
        f"activity:{activity_id}",
        f"user:{person}",
    ]
    assert sent[1][1]["type"] == "registrations.changed"


def test_hours_reach_managers_and_the_person(sent: Sent) -> None:
    org_id, person = uuid.uuid7(), uuid.uuid7()
    attendance_signals.hours_changed(org_id, [person])
    body = {"type": "hours.changed", "org_id": str(org_id)}
    assert sent == [(f"org-managers:{org_id}", body), (f"user:{person}", body)]


def test_certificate_signals_name_only_known_places(sent: Sent) -> None:
    org_id, activity_id, person = uuid.uuid7(), uuid.uuid7(), uuid.uuid7()
    certificate_signals.certificates_changed(org_id)
    certificate_signals.certificates_changed(org_id, activity_id, person)
    assert [topic for topic, _ in sent] == [
        f"org-managers:{org_id}",
        f"org-managers:{org_id}",
        f"activity:{activity_id}",
        f"user:{person}",
    ]


def test_organization_signals(sent: Sent) -> None:
    org_id, owner = uuid.uuid7(), uuid.uuid7()
    org_signals.profile_changed(org_id)
    org_signals.owned_changed(owner)
    assert sent == [
        (f"org:{org_id}", {"type": "organization.changed", "org_id": str(org_id)}),
        (f"user:{owner}", {"type": "organizations.changed"}),
    ]
