"""Live signals of posts and certificates stay with the people who may see them."""

from tests.activity_helpers import Bearer, make_org, user
from tests.conftest import ApiContext
from tests.post_helpers import join, open_org, post
from tests.realtime_helpers import (
    frames_until_pong,
    org_id_of,
    realtime_ticket,
    subscribe,
)


def test_a_draft_post_never_shows_its_id(api: ApiContext, bearer: Bearer) -> None:
    owner, _ = user(api, bearer, "owner")
    member, _ = user(api, bearer, "member")
    slug = open_org(api, owner)
    join(api, slug, member)
    listing = f"org:{org_id_of(api, slug, owner)}"

    with api.client.websocket_connect(
        f"/ws?ticket={realtime_ticket(api, member)}"
    ) as ws:
        assert subscribe(ws, listing)["op"] == "subscribed"
        drafted = post(api, owner, slug, draft=True)
        assert drafted.status_code == 201, drafted.text
        frames = [f for f in frames_until_pong(ws) if f.get("topic") == listing]
        reply = subscribe(ws, f"post:{drafted.json()['id']}")

    assert [f["type"] for f in frames] == ["posts.changed"]
    assert "post_id" not in frames[0]
    assert reply == {"op": "error", "code": "topic_not_found"}


def test_members_do_not_hear_review_work(api: ApiContext, bearer: Bearer) -> None:
    owner, _ = user(api, bearer, "owner")
    member, _ = user(api, bearer, "member")
    slug = make_org(api, owner)
    api.client.patch(
        f"/organizations/{slug}", headers=owner, json={"join_policy": "open"}
    )
    join(api, slug, member)

    with api.client.websocket_connect(
        f"/ws?ticket={realtime_ticket(api, member)}"
    ) as ws:
        reply = subscribe(ws, f"org-managers:{org_id_of(api, slug, owner)}")
        api.client.put(
            f"/organizations/{slug}/hour-rule", headers=owner, json={"multiplier": "2"}
        )
        frames = frames_until_pong(ws)

    # Hours and certificates go to managers only; a member gets nothing.
    assert reply == {"op": "error", "code": "topic_not_found"}
    assert [f for f in frames if f.get("type") == "hours.changed"] == []
