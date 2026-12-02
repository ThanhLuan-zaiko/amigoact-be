"""Regression: the lock signal must not fire for refused locks, and must not
replace the revoke that cuts the account's topics."""

from collections.abc import Callable

from tests.chat_helpers import ticket
from tests.conftest import ApiContext
from tests.integration.test_account_suspended_live_api import frames_until_pong
from tests.integration.test_platform_admin_api import register_admin
from tests.integration.test_platform_admin_workflow import grant_role

PLATFORM = "platform:00000000-0000-0000-0000-000000000000"
Bearer = Callable[[str], dict[str, str]]


def test_a_refused_lock_tells_the_account_nothing(
    api: ApiContext, bearer: Bearer
) -> None:
    body = api.register("protected")
    grant_role(body["user"]["id"], "platform_moderator")
    staff = bearer(body["tokens"]["access_token"])
    admin = register_admin(api, bearer)

    with api.client.websocket_connect(f"/ws?ticket={ticket(api, staff)}") as ws:
        refused = api.client.post(
            f"/platform/users/{body['user']['id']}/suspend",
            headers=admin,
            json={"reason": "Ly do du dai"},
        )
        frames = frames_until_pong(ws)

    assert refused.status_code == 409
    assert all(frame.get("type") != "account.suspended" for frame in frames)


def test_the_reason_reaches_only_the_locked_account(
    api: ApiContext, bearer: Bearer
) -> None:
    target = api.register("quiet")["user"]["id"]
    admin = register_admin(api, bearer)

    with api.client.websocket_connect(f"/ws?ticket={ticket(api, admin)}") as ws:
        ws.send_json({"op": "subscribe", "topic": PLATFORM})
        assert ws.receive_json()["op"] == "subscribed"
        locked = api.client.post(
            f"/platform/users/{target}/suspend",
            headers=admin,
            json={"reason": "Ly do rieng tu"},
        )
        frames = frames_until_pong(ws)

    assert locked.status_code == 200, locked.text
    assert [frame["type"] for frame in frames] == ["platform.changed"]
