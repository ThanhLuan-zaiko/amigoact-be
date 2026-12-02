"""Regression: a hide is not told as a suspension, an unhide tells nothing, a
bulk suspension tells members too, and outsiders never hear the reason."""

from collections.abc import Callable

from tests.chat_helpers import ticket
from tests.conftest import ApiContext
from tests.integration.test_account_suspended_live_api import frames_until_pong
from tests.integration.test_organization_suspended_live_api import org_id
from tests.integration.test_platform_admin_api import register_admin
from tests.post_helpers import join, open_org

Bearer = Callable[[str], dict[str, str]]
EVENT = "organization.suspended"
HIDDEN = "organization.hidden"


def test_hiding_is_told_as_hidden_and_unhiding_tells_nothing(
    api: ApiContext, bearer: Bearer
) -> None:
    owner = bearer(api.register("owner")["tokens"]["access_token"])
    member = bearer(api.register("member")["tokens"]["access_token"])
    slug = open_org(api, owner)
    join(api, slug, member)
    target = org_id(api, slug, owner)
    admin = register_admin(api, bearer)

    with api.client.websocket_connect(f"/ws?ticket={ticket(api, member)}") as ws:
        hidden = api.client.post(
            f"/platform/organizations/{target}/hide",
            headers=admin,
            json={"reason": "Ly do du dai"},
        )
        frames = frames_until_pong(ws)
        shown = api.client.post(
            f"/platform/organizations/{target}/unhide", headers=admin, json={}
        )
        after = frames_until_pong(ws)

    assert hidden.status_code == 200, hidden.text
    assert shown.status_code == 200, shown.text
    assert all(frame.get("type") != EVENT for frame in frames)
    assert [f["reason"] for f in frames if f.get("type") == HIDDEN] == ["Ly do du dai"]
    assert all(frame.get("type") not in (EVENT, HIDDEN) for frame in after)


def test_a_bulk_suspension_tells_members_too(api: ApiContext, bearer: Bearer) -> None:
    owner = bearer(api.register("owner")["tokens"]["access_token"])
    member = bearer(api.register("member")["tokens"]["access_token"])
    outsider = bearer(api.register("outsider")["tokens"]["access_token"])
    slug = open_org(api, owner)
    join(api, slug, member)
    target = org_id(api, slug, owner)
    admin = register_admin(api, bearer)

    with (
        api.client.websocket_connect(f"/ws?ticket={ticket(api, member)}") as m,
        api.client.websocket_connect(f"/ws?ticket={ticket(api, outsider)}") as x,
    ):
        done = api.client.post(
            "/platform/organizations/bulk",
            headers=admin,
            json={"action": "suspend", "org_ids": [target], "reason": "Ly do du dai"},
        )
        to_member = frames_until_pong(m)
        to_outsider = frames_until_pong(x)

    assert done.status_code == 200, done.text
    assert done.json()["succeeded"] == 1
    assert [f["reason"] for f in to_member if f.get("type") == EVENT] == [
        "Ly do du dai"
    ]
    assert all(frame.get("type") != EVENT for frame in to_outsider)
