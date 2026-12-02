"""Live activity signals never reveal a draft to someone who cannot read it."""

from tests.activity_helpers import Bearer, draft, make_org, user
from tests.conftest import ApiContext
from tests.notification_helpers import make_admin
from tests.post_helpers import join, open_org
from tests.realtime_helpers import (
    frames_until_pong,
    org_id_of,
    realtime_ticket,
    subscribe,
)


def test_a_draft_topic_is_closed_to_members(api: ApiContext, bearer: Bearer) -> None:
    owner, _ = user(api, bearer, "owner")
    member, _ = user(api, bearer, "member")
    slug = open_org(api, owner)
    join(api, slug, member)
    hidden = draft(api, owner, slug)

    with api.client.websocket_connect(
        f"/ws?ticket={realtime_ticket(api, member)}"
    ) as ws:
        reply = subscribe(ws, f"activity:{hidden['id']}")

    assert reply == {"op": "error", "code": "topic_not_found"}


def test_the_org_signal_carries_no_activity_id(api: ApiContext, bearer: Bearer) -> None:
    owner, _ = user(api, bearer, "owner")
    member, _ = user(api, bearer, "member")
    slug = open_org(api, owner)
    join(api, slug, member)
    listing = f"org:{org_id_of(api, slug, owner)}"

    with api.client.websocket_connect(
        f"/ws?ticket={realtime_ticket(api, member)}"
    ) as ws:
        assert subscribe(ws, listing)["op"] == "subscribed"
        draft(api, owner, slug)
        frames = [f for f in frames_until_pong(ws) if f.get("topic") == listing]

    assert [f["type"] for f in frames] == ["activities.changed"]
    assert "activity_id" not in frames[0]


def test_a_demoted_admin_loses_draft_topics(api: ApiContext, bearer: Bearer) -> None:
    owner, _ = user(api, bearer, "owner")
    admin, admin_id = user(api, bearer, "admin")
    slug = make_org(api, owner)
    make_admin(api, owner, slug, admin, admin_id)
    hidden = draft(api, owner, slug)
    topic = f"activity:{hidden['id']}"

    with api.client.websocket_connect(
        f"/ws?ticket={realtime_ticket(api, admin)}"
    ) as ws:
        assert subscribe(ws, topic)["op"] == "subscribed"
        api.client.patch(
            f"/organizations/{slug}/members/{admin_id}",
            headers=owner,
            json={"role": "member", "reason": "Thay doi nhan su"},
        )
        frames = frames_until_pong(ws)

    assert {"op": "revoked", "topic": topic} in frames
    assert [f for f in frames if f.get("topic") == topic and "type" in f] == []
