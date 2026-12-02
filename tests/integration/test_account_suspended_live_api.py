"""Integration tests: a locked account hears why, live, before losing its topics."""

from collections.abc import Callable
from typing import Any

from starlette.testclient import WebSocketTestSession

from tests.chat_helpers import ticket
from tests.conftest import ApiContext
from tests.integration.test_platform_admin_api import create_org, register_admin

Bearer = Callable[[str], dict[str, str]]


def frames_until_pong(socket: WebSocketTestSession) -> list[dict[str, Any]]:
    socket.send_json({"op": "ping"})
    frames: list[dict[str, Any]] = []
    while (frame := socket.receive_json()) != {"op": "pong"}:
        frames.append(frame)
    return frames


def test_a_lock_tells_the_open_socket_the_reason_first(
    api: ApiContext, bearer: Bearer
) -> None:
    body = api.register("locked")
    member = bearer(body["tokens"]["access_token"])
    member_id = body["user"]["id"]
    create_org(api, member)
    admin = register_admin(api, bearer)

    with api.client.websocket_connect(f"/ws?ticket={ticket(api, member)}") as ws:
        locked = api.client.post(
            f"/platform/users/{member_id}/suspend",
            headers=admin,
            json={"reason": "Tai khoan gui spam"},
        )
        frames = frames_until_pong(ws)

    assert locked.status_code == 200, locked.text
    assert frames[0] == {
        "type": "account.suspended",
        "reason": "Tai khoan gui spam",
        "topic": f"user:{member_id}",
    }
    assert {"op": "revoked", "topic": f"user:{member_id}"} in frames[1:]
