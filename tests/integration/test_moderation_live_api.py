"""Integration tests: hidden or deleted posts, removed or demoted members and
revoked platform staff hear the reason live, and the reason is required."""

from collections.abc import Callable
from typing import Any

from sqlalchemy import select

from src.app import app
from src.models.platform import AccessAuditLog
from tests.activity_helpers import user
from tests.chat_helpers import ticket
from tests.conftest import ApiContext
from tests.integration.test_account_suspended_live_api import frames_until_pong
from tests.integration.test_platform_admin_api import register_admin
from tests.integration.test_platform_admin_workflow import grant_role
from tests.post_helpers import created, join, open_org, post

Bearer = Callable[[str], dict[str, str]]
REASON = {"reason": "Noi dung vi pham"}


def people(api: ApiContext, bearer: Bearer) -> tuple[Any, Any, str, str]:
    owner = bearer(api.register("owner")["tokens"]["access_token"])
    body = api.register("member")
    member = bearer(body["tokens"]["access_token"])
    slug = open_org(api, owner)
    join(api, slug, member)
    return owner, member, body["user"]["id"], slug


def listen(ws: Any, topic: str) -> None:
    ws.send_json({"op": "subscribe", "topic": topic})
    assert ws.receive_json()["op"] == "subscribed"


def test_hiding_a_post_tells_open_pages_but_not_the_moderator(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, member, _, slug = people(api, bearer)
    post_id = post(api, member, slug).json()["id"]
    path = f"/posts/{post_id}/hide"

    assert api.client.post(path, headers=owner, json={}).status_code == 422
    with (
        api.client.websocket_connect(f"/ws?ticket={ticket(api, member)}") as m,
        api.client.websocket_connect(f"/ws?ticket={ticket(api, owner)}") as o,
    ):
        listen(m, f"post:{post_id}")
        listen(o, f"post:{post_id}")
        hidden = api.client.post(path, headers=owner, json=REASON)
        to_member = frames_until_pong(m)
        to_owner = frames_until_pong(o)

    assert hidden.status_code == 204, hidden.text
    assert to_member == [
        {
            "type": "post.hidden",
            "post_id": post_id,
            "org_id": to_member[0]["org_id"],
            "slug": slug,
            "reason": "Noi dung vi pham",
            "topic": f"post:{post_id}",
        }
    ]
    assert to_owner == []


def test_deleting_someone_elses_post_needs_a_reason_and_tells_the_reader(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, member, _, slug = people(api, bearer)
    post_id = post(api, member, slug).json()["id"]
    own_id = post(api, member, slug).json()["id"]

    missing = api.client.delete(f"/posts/{post_id}", headers=owner)
    assert missing.status_code == 422
    assert missing.json()["detail"][0]["type"] == "missing"
    with api.client.websocket_connect(f"/ws?ticket={ticket(api, member)}") as ws:
        listen(ws, f"post:{post_id}")
        deleted = api.client.request(
            "DELETE", f"/posts/{post_id}", headers=owner, json=REASON
        )
        frames = frames_until_pong(ws)

    assert deleted.status_code == 204, deleted.text
    assert [(f["type"], f["reason"]) for f in frames] == [
        ("post.deleted", "Noi dung vi pham")
    ]
    # Authors delete their own posts without giving a reason.
    assert api.client.delete(f"/posts/{own_id}", headers=member).status_code == 204


def test_removing_a_member_needs_a_reason(api: ApiContext, bearer: Bearer) -> None:
    owner, _, member_id, slug = people(api, bearer)
    path = f"/organizations/{slug}/members/{member_id}"

    assert api.client.delete(path, headers=owner).status_code == 422
    removed = api.client.request("DELETE", path, headers=owner, json=REASON)
    assert removed.status_code == 204, removed.text


def test_demoting_an_admin_tells_them_why(api: ApiContext, bearer: Bearer) -> None:
    owner, member, member_id, slug = people(api, bearer)
    path = f"/organizations/{slug}/members/{member_id}"
    api.client.patch(path, headers=owner, json={"role": "admin"})

    refused = api.client.patch(path, headers=owner, json={"role": "member"})
    assert refused.status_code == 422
    with api.client.websocket_connect(f"/ws?ticket={ticket(api, member)}") as ws:
        demoted = api.client.patch(
            path, headers=owner, json={"role": "member", **REASON}
        )
        frames = frames_until_pong(ws)

    assert demoted.status_code == 204, demoted.text
    told = [f for f in frames if f.get("type") == "organization.demoted"]
    assert [(f["slug"], f["reason"]) for f in told] == [(slug, "Noi dung vi pham")]
    # A plain member staying a plain member needs no reason.
    again = api.client.patch(path, headers=owner, json={"role": "member"})
    assert again.status_code == 204


def test_taking_every_role_away_tells_the_member(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, member, member_id, slug = people(api, bearer)
    base = f"/organizations/{slug}/members/{member_id}"
    api.client.patch(base, headers=owner, json={"role": "admin"})

    refused = api.client.put(f"{base}/roles", headers=owner, json={"role_ids": []})
    assert refused.status_code == 422
    with api.client.websocket_connect(f"/ws?ticket={ticket(api, member)}") as ws:
        cleared = api.client.put(
            f"{base}/roles", headers=owner, json={"role_ids": [], **REASON}
        )
        frames = frames_until_pong(ws)

    assert cleared.status_code == 200, cleared.text
    assert any(f.get("type") == "organization.demoted" for f in frames)


def test_revoking_platform_staff_tells_them_and_keeps_the_reason(
    api: ApiContext, bearer: Bearer
) -> None:
    admin = register_admin(api, bearer)
    body = api.register("staff")
    grant_role(body["user"]["id"], "platform_moderator")
    staff = bearer(body["tokens"]["access_token"])
    path = f"/platform/admins/{body['user']['id']}"

    assert api.client.delete(path, headers=admin).status_code == 422
    with api.client.websocket_connect(f"/ws?ticket={ticket(api, staff)}") as ws:
        revoked = api.client.request("DELETE", path, headers=admin, json=REASON)
        frames = frames_until_pong(ws)

    assert revoked.status_code == 204, revoked.text
    told = [f for f in frames if f.get("type") == "platform.revoked"]
    assert [f["reason"] for f in told] == ["Noi dung vi pham"]
    with app.state.engine.connect() as connection:
        metadata = connection.scalars(
            select(AccessAuditLog.metadata_json).where(
                AccessAuditLog.action == "platform.admin.revoke",
                AccessAuditLog.resource_id == body["user"]["id"],
            )
        ).all()
    assert [(item or {}).get("reason") for item in metadata] == ["Noi dung vi pham"]


def test_manager_removes_a_members_post(api: ApiContext, bearer: Bearer) -> None:
    owner, _ = user(api, bearer, "mod")
    member, _ = user(api, bearer, "rule")
    slug = open_org(api, owner)
    join(api, slug, member)
    item = created(api, member, slug)

    removed = api.client.request(
        "DELETE",
        f"/posts/{item['id']}",
        headers=owner,
        json={"reason": "Ly do kiem duyet"},
    )
    assert removed.status_code == 204
