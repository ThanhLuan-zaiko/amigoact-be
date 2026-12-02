"""Integration tests for the platform administration API."""

from collections.abc import Callable
from typing import Any

from sqlalchemy import func, insert, select

from src.app import app
from src.models.organizations import Role
from src.models.platform import PlatformUserRole
from tests.conftest import ORG_FIELDS, ApiContext

Bearer = Callable[[str], dict[str, str]]

LEGAL = {
    "legal_name": "Cong ty TNHH AmigoACT",
    "tax_code": "0101234567",
    "license_number": "GP-001",
}


def register_admin(api: ApiContext, bearer: Bearer) -> dict[str, str]:
    user = api.register("platform-admin")
    token = user["tokens"]["access_token"]
    with app.state.engine.begin() as connection:
        role_id = connection.scalar(
            select(Role.id).where(Role.org_id.is_(None), Role.code == "platform_admin")
        )
        assert role_id is not None
        connection.execute(
            insert(PlatformUserRole).values(
                user_id=user["user"]["id"],
                role_id=role_id,
                granted_at=func.now(),
            )
        )
    return bearer(token)


def create_org(
    api: ApiContext, headers: dict[str, str], **extra: Any
) -> dict[str, Any]:
    response = api.client.post(
        "/organizations",
        headers=headers,
        json={**ORG_FIELDS, "name": f"CLB {api.tag}", **extra},
    )
    assert response.status_code == 201, response.text
    body: dict[str, Any] = response.json()
    return body


def test_platform_access_denies_normal_users(api: ApiContext, bearer: Bearer) -> None:
    headers = bearer(api.register()["tokens"]["access_token"])

    response = api.client.get("/platform/stats", headers=headers)

    assert response.status_code == 403
    assert response.json()["detail"] == "platform_forbidden"


def test_admin_can_list_verify_suspend_hide_and_read_audit(
    api: ApiContext, bearer: Bearer
) -> None:
    owner_headers = bearer(api.register("owner")["tokens"]["access_token"])
    org = create_org(api, owner_headers, **LEGAL)
    admin_headers = register_admin(api, bearer)
    org_id = org["id"]

    response = api.client.get("/platform/access", headers=admin_headers)
    assert response.status_code == 200, response.text
    assert "platform.organizations.verify" in response.json()["permissions"]

    response = api.client.get("/platform/stats", headers=admin_headers)
    assert response.status_code == 200, response.text
    assert response.json()["organizations_total"] >= 1

    response = api.client.get(
        "/platform/organizations", headers=admin_headers, params={"q": api.tag}
    )
    assert response.status_code == 200, response.text
    assert response.json()["items"][0]["id"] == org_id

    response = api.client.patch(
        f"/platform/organizations/{org_id}/verification",
        headers=admin_headers,
        json={"status": "verified", "note": "Da doi chieu giay phep"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["legal_status"] == "verified"
    assert response.json()["verified_by"] is not None

    response = api.client.post(
        f"/platform/organizations/{org_id}/hide",
        headers=admin_headers,
        json={"reason": "Noi dung cong khai chua phu hop"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["platform_hidden"] is True

    response = api.client.post(
        f"/platform/organizations/{org_id}/suspend",
        headers=admin_headers,
        json={"reason": "Vi pham tieu chuan cong dong"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "suspended"

    response = api.client.get("/platform/audit-logs", headers=admin_headers)
    assert response.status_code == 200, response.text
    actions = {item["action"] for item in response.json()["items"]}
    assert "platform.organization.verification" in actions
    assert "platform.organization.suspend" in actions
    assert "platform.organization.hide" in actions


def test_verification_requires_legal_details(api: ApiContext, bearer: Bearer) -> None:
    owner_headers = bearer(api.register("owner")["tokens"]["access_token"])
    org = create_org(api, owner_headers)
    admin_headers = register_admin(api, bearer)

    response = api.client.patch(
        f"/platform/organizations/{org['id']}/verification",
        headers=admin_headers,
        json={"status": "verified"},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "legal_details_incomplete"


def test_grant_and_revoke_platform_admin(api: ApiContext, bearer: Bearer) -> None:
    admin_headers = register_admin(api, bearer)
    target = api.register("moderator")["user"]

    response = api.client.post(
        "/platform/admins",
        headers=admin_headers,
        json={"email": target["email"], "role": "platform_moderator"},
    )
    assert response.status_code == 201, response.text
    assert response.json()["roles"] == ["platform_moderator"]

    response = api.client.request(
        "DELETE",
        f"/platform/admins/{target['id']}",
        headers=admin_headers,
        json={"reason": "Ly do kiem duyet"},
    )
    assert response.status_code == 204, response.text


def test_audit_log_summary_counts_actions_in_window(
    api: ApiContext, bearer: Bearer
) -> None:
    owner_headers = bearer(api.register("owner")["tokens"]["access_token"])
    org = create_org(api, owner_headers)
    admin_headers = register_admin(api, bearer)

    response = api.client.post(
        f"/platform/organizations/{org['id']}/suspend",
        headers=admin_headers,
        json={"reason": "Vi pham tieu chuan cong dong"},
    )
    assert response.status_code == 200, response.text

    response = api.client.get("/platform/audit-logs/summary", headers=admin_headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["days"] == 30
    assert body["total"] >= 1
    assert body["actors"] >= 1
    assert len(body["by_day"]) == 30
    assert sum(row["count"] for row in body["by_day"]) == body["total"]
    assert body["by_day"][-1]["count"] >= 1

    user_headers = bearer(api.register()["tokens"]["access_token"])
    response = api.client.get("/platform/audit-logs/summary", headers=user_headers)
    assert response.status_code == 403
    assert response.json()["detail"] == "platform_forbidden"
