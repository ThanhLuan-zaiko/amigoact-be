"""Regression: a moderation step refused for a missing reason changes nothing,
post topics follow the post's read rules, and undoing a hide tells nobody."""

from collections.abc import Callable

from tests.chat_helpers import ticket
from tests.conftest import ApiContext
from tests.integration.test_account_suspended_live_api import frames_until_pong
from tests.integration.test_moderation_live_api import REASON, listen, people
from tests.post_helpers import post

Bearer = Callable[[str], dict[str, str]]


def test_a_hide_without_a_reason_leaves_the_post_visible(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, member, _, slug = people(api, bearer)
    post_id = post(api, member, slug).json()["id"]

    api.client.post(f"/posts/{post_id}/hide", headers=owner, json={})

    assert api.client.get(f"/posts/{post_id}", headers=member).status_code == 200


def test_a_removal_without_a_reason_keeps_the_member(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, member, member_id, slug = people(api, bearer)

    api.client.delete(f"/organizations/{slug}/members/{member_id}", headers=owner)

    assert api.client.get(f"/organizations/{slug}/members", headers=member).is_success


def test_outsiders_cannot_listen_to_a_members_only_post(
    api: ApiContext, bearer: Bearer
) -> None:
    _, member, _, slug = people(api, bearer)
    outsider = bearer(api.register("outsider")["tokens"]["access_token"])
    post_id = post(api, member, slug, visibility="members").json()["id"]

    with api.client.websocket_connect(f"/ws?ticket={ticket(api, outsider)}") as ws:
        ws.send_json({"op": "subscribe", "topic": f"post:{post_id}"})
        answer = ws.receive_json()

    assert answer == {"op": "error", "code": "topic_not_found"}


def test_unhiding_sends_no_moderation_notice(api: ApiContext, bearer: Bearer) -> None:
    owner, member, _, slug = people(api, bearer)
    post_id = post(api, owner, slug).json()["id"]
    api.client.post(f"/posts/{post_id}/hide", headers=owner, json=REASON)

    with api.client.websocket_connect(f"/ws?ticket={ticket(api, owner)}") as ws:
        listen(ws, f"post:{post_id}")
        # A member cannot even see the hidden post, let alone bring it back.
        shown = api.client.post(f"/posts/{post_id}/unhide", headers=member)
        assert shown.status_code == 404
        api.client.post(f"/posts/{post_id}/unhide", headers=owner)
        frames = frames_until_pong(ws)

    # Open pages only reload (rollout phase 3); no hidden or deleted notice goes out.
    assert [frame["type"] for frame in frames] == ["post.changed"]
    assert frames[0]["post_id"] == post_id
