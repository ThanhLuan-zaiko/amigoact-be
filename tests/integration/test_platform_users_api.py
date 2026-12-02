"""Integration tests for platform accounts: search, detail, lock and unlock."""

from collections.abc import Callable

from sqlalchemy import select

from src.app import app
from src.models.platform import AccessAuditLog
from tests.conftest import ApiContext
from tests.integration.test_platform_admin_api import create_org, register_admin
from tests.integration.test_platform_admin_workflow import grant_role

Bearer = Callable[[str], dict[str, str]]


def test_admin_finds_reads_locks_and_unlocks_an_account(
    api: ApiContext, bearer: Bearer
) -> None:
    body = api.register("member")
    member = bearer(body["tokens"]["access_token"])
    member_id = body["user"]["id"]
    create_org(api, member)
    admin = register_admin(api, bearer)

    found = api.client.get(
        "/platform/users", headers=admin, params={"q": api.email("member")}
    )
    assert found.status_code == 200, found.text
    assert [item["id"] for item in found.json()["items"]] == [member_id]
    assert found.json()["items"][0]["organization_count"] >= 1

    detail = api.client.get(f"/platform/users/{member_id}", headers=admin)
    assert detail.status_code == 200, detail.text
    assert detail.json()["memberships"][0]["is_owner"] is True
    assert detail.json()["active_sessions"] >= 1

    locked = api.client.post(
        f"/platform/users/{member_id}/suspend",
        headers=admin,
        json={"reason": "Tai khoan gui spam"},
    )
    assert locked.status_code == 200, locked.text
    assert locked.json()["status"] == "suspended"
    assert locked.json()["active_sessions"] == 0

    # The locked person's token stops working at once.
    refused = api.client.get("/account/me", headers=member)
    assert refused.status_code in (401, 403)

    suspended = api.client.get(
        "/platform/users", headers=admin, params={"state": "suspended", "q": api.tag}
    )
    assert member_id in [item["id"] for item in suspended.json()["items"]]

    unlocked = api.client.post(
        f"/platform/users/{member_id}/unsuspend", headers=admin, json={}
    )
    assert unlocked.status_code == 200, unlocked.text
    assert unlocked.json()["status"] == "active"

    with app.state.engine.connect() as connection:
        actions = connection.scalars(
            select(AccessAuditLog.action).where(AccessAuditLog.resource_id == member_id)
        ).all()
    assert {"platform.user.suspend", "platform.user.unsuspend"} <= set(actions)


def test_lock_refuses_self_staff_and_short_reasons(
    api: ApiContext, bearer: Bearer
) -> None:
    admin = register_admin(api, bearer)
    me = api.client.get("/account/me", headers=admin).json()
    staff = api.register("moderator")
    grant_role(staff["user"]["id"], "platform_moderator")

    response = api.client.post(
        f"/platform/users/{me['id']}/suspend",
        headers=admin,
        json={"reason": "Ly do du"},
    )
    assert response.json()["detail"] == "platform_cannot_suspend_self"

    response = api.client.post(
        f"/platform/users/{staff['user']['id']}/suspend",
        headers=admin,
        json={"reason": "Ly do du"},
    )
    assert response.status_code == 409
    assert response.json()["detail"] == "platform_user_protected"

    target = api.register("target")["user"]["id"]
    response = api.client.post(
        f"/platform/users/{target}/suspend", headers=admin, json={"reason": "ab"}
    )
    assert response.status_code == 422

    response = api.client.post(
        f"/platform/users/{target}/unsuspend", headers=admin, json={}
    )
    assert response.json()["detail"] == "user_not_suspended"


def test_moderators_read_accounts_but_cannot_lock_them(
    api: ApiContext, bearer: Bearer
) -> None:
    body = api.register("mod")
    grant_role(body["user"]["id"], "platform_moderator")
    moderator = bearer(body["tokens"]["access_token"])
    target = api.register("someone")["user"]["id"]

    assert api.client.get("/platform/users", headers=moderator).status_code == 200
    response = api.client.post(
        f"/platform/users/{target}/suspend",
        headers=moderator,
        json={"reason": "Khong duoc phep"},
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "platform_forbidden"
