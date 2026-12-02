"""Integration tests: members of a suspended or hidden organization hear why, live."""

from collections.abc import Callable

from tests.chat_helpers import ticket
from tests.conftest import ApiContext
from tests.integration.test_account_suspended_live_api import frames_until_pong
from tests.integration.test_platform_admin_api import register_admin
from tests.post_helpers import join, open_org

Bearer = Callable[[str], dict[str, str]]


def org_id(api: ApiContext, slug: str, headers: dict[str, str]) -> str:
    value: str = api.client.get(f"/organizations/{slug}", headers=headers).json()["id"]
    return value


def test_a_suspension_tells_members_and_the_owner_the_reason(
    api: ApiContext, bearer: Bearer
) -> None:
    owner_body = api.register("owner")
    owner = bearer(owner_body["tokens"]["access_token"])
    member_body = api.register("member")
    member = bearer(member_body["tokens"]["access_token"])
    slug = open_org(api, owner)
    join(api, slug, member)
    target = org_id(api, slug, owner)
    name = api.client.get(f"/organizations/{slug}", headers=owner).json()["name"]
    admin = register_admin(api, bearer)

    with (
        api.client.websocket_connect(f"/ws?ticket={ticket(api, member)}") as m,
        api.client.websocket_connect(f"/ws?ticket={ticket(api, owner)}") as o,
    ):
        m.send_json({"op": "subscribe", "topic": f"org:{target}"})
        assert m.receive_json()["op"] == "subscribed"
        suspended = api.client.post(
            f"/platform/organizations/{target}/suspend",
            headers=admin,
            json={"reason": "Vi pham dieu khoan"},
        )
        to_member = frames_until_pong(m)
        to_owner = frames_until_pong(o)

    assert suspended.status_code == 200, suspended.text
    expected = {
        "type": "organization.suspended",
        "org_id": target,
        "slug": slug,
        "name": name,
        "reason": "Vi pham dieu khoan",
    }
    assert to_member[0] == {**expected, "topic": f"user:{member_body['user']['id']}"}
    assert {"op": "revoked", "topic": f"org:{target}"} in to_member[1:]
    assert {**expected, "topic": f"user:{owner_body['user']['id']}"} in to_owner


def test_a_hide_tells_members_the_reason_and_keeps_their_topics(
    api: ApiContext, bearer: Bearer
) -> None:
    owner = bearer(api.register("owner")["tokens"]["access_token"])
    member_body = api.register("member")
    member = bearer(member_body["tokens"]["access_token"])
    slug = open_org(api, owner)
    join(api, slug, member)
    target = org_id(api, slug, owner)
    admin = register_admin(api, bearer)

    with api.client.websocket_connect(f"/ws?ticket={ticket(api, member)}") as ws:
        ws.send_json({"op": "subscribe", "topic": f"org:{target}"})
        assert ws.receive_json()["op"] == "subscribed"
        hidden = api.client.post(
            f"/platform/organizations/{target}/hide",
            headers=admin,
            json={"reason": "Noi dung chua phu hop"},
        )
        frames = frames_until_pong(ws)

    assert hidden.status_code == 200, hidden.text
    assert frames[0]["type"] == "organization.hidden"
    assert frames[0]["slug"] == slug
    assert frames[0]["reason"] == "Noi dung chua phu hop"
    # Hiding only leaves the public directory; members keep hearing the organization.
    assert {"op": "revoked", "topic": f"org:{target}"} not in frames
