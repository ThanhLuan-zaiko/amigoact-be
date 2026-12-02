"""Integration tests for the verification workflow, role changes, and audit views."""

from collections.abc import Callable
from typing import Any

from sqlalchemy import insert, select

from src.app import app
from src.models.auth import User
from src.models.organizations import Role
from src.models.platform import PlatformUserRole
from tests.conftest import ApiContext
from tests.integration.test_platform_admin_api import (
    LEGAL,
    create_org,
    register_admin,
)

Bearer = Callable[[str], dict[str, str]]


def grant_role(user_id: str, code: str) -> None:
    with app.state.engine.begin() as connection:
        role_id = connection.scalar(
            select(Role.id).where(Role.org_id.is_(None), Role.code == code)
        )
        connection.execute(
            insert(PlatformUserRole).values(user_id=user_id, role_id=role_id)
        )


def verify(api: ApiContext, admin: dict[str, str], org_id: str) -> None:
    response = api.client.patch(
        f"/platform/organizations/{org_id}/verification",
        headers=admin,
        json={"status": "verified"},
    )
    assert response.status_code == 200, response.text


def audit_items(
    api: ApiContext, admin: dict[str, str], **params: Any
) -> list[dict[str, Any]]:
    response = api.client.get("/platform/audit-logs", headers=admin, params=params)
    assert response.status_code == 200, response.text
    items: list[dict[str, Any]] = response.json()["items"]
    return items


def test_owner_requests_and_withdraws_verification(
    api: ApiContext, bearer: Bearer
) -> None:
    owner = bearer(api.register("owner")["tokens"]["access_token"])
    org = create_org(api, owner)
    path = f"/organizations/{org['slug']}/verification-request"

    response = api.client.post(path, headers=owner)
    assert response.status_code == 409
    assert response.json()["detail"] == "legal_details_incomplete"

    response = api.client.patch(
        f"/organizations/{org['slug']}", headers=owner, json=LEGAL
    )
    assert response.status_code == 200, response.text
    response = api.client.post(path, headers=owner)
    assert response.status_code == 200, response.text
    assert response.json()["legal_status"] == "pending"

    response = api.client.post(path, headers=owner)
    assert response.status_code == 409
    assert response.json()["detail"] == "verification_already_requested"

    admin = register_admin(api, bearer)
    actions = {item["action"] for item in audit_items(api, admin, org_id=org["id"])}
    assert "organization.verification.request" in actions

    response = api.client.delete(path, headers=owner)
    assert response.status_code == 200, response.text
    assert response.json()["legal_status"] == "none"
    response = api.client.delete(path, headers=owner)
    assert response.status_code == 409
    assert response.json()["detail"] == "verification_not_requested"

    stranger = bearer(api.register("stranger")["tokens"]["access_token"])
    assert api.client.post(path, headers=stranger).status_code in (403, 404)


def test_changing_legal_identity_sends_verified_org_back_to_pending(
    api: ApiContext, bearer: Bearer
) -> None:
    owner = bearer(api.register("owner")["tokens"]["access_token"])
    org = create_org(api, owner, **LEGAL)
    admin = register_admin(api, bearer)
    verify(api, admin, org["id"])
    path = f"/organizations/{org['slug']}"

    # Same legal values and other fields keep the badge.
    response = api.client.patch(
        path, headers=owner, json={**LEGAL, "description": "Mo ta moi"}
    )
    assert response.status_code == 200, response.text
    assert response.json()["legal_status"] == "verified"

    response = api.client.post(f"{path}/verification-request", headers=owner)
    assert response.status_code == 409
    assert response.json()["detail"] == "organization_already_verified"

    response = api.client.patch(path, headers=owner, json={"tax_code": "0109876543"})
    assert response.status_code == 200, response.text
    assert response.json()["legal_status"] == "pending"

    detail = api.client.get(f"/platform/organizations/{org['id']}", headers=admin)
    assert detail.json()["verified_by"] is None
    assert detail.json()["verified_at"] is None
    reset = [
        item
        for item in audit_items(api, admin, org_id=org["id"])
        if item["action"] == "organization.verification.reset"
    ]
    assert reset and reset[0]["metadata"] == {"fields": ["tax_code"]}


def test_detail_names_the_verifier(api: ApiContext, bearer: Bearer) -> None:
    owner = bearer(api.register("owner")["tokens"]["access_token"])
    org = create_org(api, owner, **LEGAL)
    admin = register_admin(api, bearer)
    verify(api, admin, org["id"])

    body = api.client.get(f"/platform/organizations/{org['id']}", headers=admin).json()

    assert body["verified_by_name"] == "Test User"
    assert body["member_count"] >= 1


def test_change_role_replaces_grants_and_is_audited(
    api: ApiContext, bearer: Bearer
) -> None:
    admin = register_admin(api, bearer)
    target = api.register("moderator")["user"]
    grant_role(target["id"], "platform_moderator")
    path = f"/platform/admins/{target['id']}"

    response = api.client.patch(path, headers=admin, json={"role": "platform_admin"})
    assert response.status_code == 200, response.text
    assert response.json()["roles"] == ["platform_admin"]

    response = api.client.patch(path, headers=admin, json={"role": "platform_admin"})
    assert response.status_code == 409
    assert response.json()["detail"] == "platform_role_unchanged"

    listed = api.client.get("/platform/admins", headers=admin).json()
    roles = next(item["roles"] for item in listed if item["user_id"] == target["id"])
    assert roles == ["platform_admin"]

    log = audit_items(api, admin, action="platform.admin.role_change")[0]
    assert log["target_email"] == target["email"]
    assert log["metadata"]["from"] == ["platform_moderator"]
    assert log["metadata"]["to"] == "platform_admin"


def test_change_role_refuses_self_and_unknown_people(
    api: ApiContext, bearer: Bearer
) -> None:
    admin_user = api.register("self-admin")
    grant_role(admin_user["user"]["id"], "platform_admin")
    admin = bearer(admin_user["tokens"]["access_token"])

    response = api.client.patch(
        f"/platform/admins/{admin_user['user']['id']}",
        headers=admin,
        json={"role": "platform_moderator"},
    )
    assert response.status_code == 409
    assert response.json()["detail"] == "platform_cannot_change_self"

    plain = api.register("plain")["user"]
    response = api.client.patch(
        f"/platform/admins/{plain['id']}",
        headers=admin,
        json={"role": "platform_moderator"},
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "platform_admin_not_found"


def test_revoke_removes_every_grant_and_names_the_target(
    api: ApiContext, bearer: Bearer
) -> None:
    admin = register_admin(api, bearer)
    target = api.register("double")["user"]
    grant_role(target["id"], "platform_moderator")
    grant_role(target["id"], "platform_admin")

    response = api.client.request(
        "DELETE",
        f"/platform/admins/{target['id']}",
        headers=admin,
        json={"reason": "Ly do kiem duyet"},
    )
    assert response.status_code == 204, response.text

    with app.state.engine.begin() as connection:
        left = connection.execute(
            select(PlatformUserRole).where(PlatformUserRole.user_id == target["id"])
        ).all()
    assert left == []
    log = audit_items(api, admin, action="platform.admin.revoke")[0]
    assert log["target_email"] == target["email"]
    assert log["metadata"]["roles"] == ["platform_admin", "platform_moderator"]


def test_grant_requires_a_verified_email(api: ApiContext, bearer: Bearer) -> None:
    admin = register_admin(api, bearer)
    target = api.register("unverified", verified=False)["user"]

    response = api.client.post(
        "/platform/admins",
        headers=admin,
        json={"email": target["email"], "role": "platform_moderator"},
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "platform_email_unverified"


def test_hidden_and_unlisted_are_separate_filters(
    api: ApiContext, bearer: Bearer
) -> None:
    owner = bearer(api.register("owner")["tokens"]["access_token"])
    unlisted = create_org(api, owner)
    response = api.client.patch(
        f"/organizations/{unlisted['slug']}",
        headers=owner,
        json={"listed_publicly": False},
    )
    assert response.status_code == 200, response.text
    admin = register_admin(api, bearer)

    def ids(visibility: str) -> set[str]:
        response = api.client.get(
            "/platform/organizations",
            headers=admin,
            params={"q": api.tag, "visibility": visibility},
        )
        assert response.status_code == 200, response.text
        return {item["id"] for item in response.json()["items"]}

    assert unlisted["id"] in ids("unlisted")
    assert unlisted["id"] not in ids("hidden")
    assert unlisted["id"] not in ids("public")

    stats = api.client.get("/platform/stats", headers=admin).json()
    assert stats["organizations_unlisted"] >= 1


def test_search_treats_wildcards_literally(api: ApiContext, bearer: Bearer) -> None:
    owner = bearer(api.register("owner")["tokens"]["access_token"])
    create_org(api, owner)
    admin = register_admin(api, bearer)

    response = api.client.get(
        "/platform/organizations", headers=admin, params={"q": "%_%"}
    )

    assert response.status_code == 200, response.text
    assert all("%" in item["name"] for item in response.json()["items"])


def test_audit_filters_by_time_and_summary_follows_org(
    api: ApiContext, bearer: Bearer
) -> None:
    owner = bearer(api.register("owner")["tokens"]["access_token"])
    org = create_org(api, owner)
    admin = register_admin(api, bearer)
    response = api.client.post(
        f"/platform/organizations/{org['id']}/hide",
        headers=admin,
        json={"reason": "Noi dung chua phu hop"},
    )
    assert response.status_code == 200, response.text

    assert audit_items(api, admin, org_id=org["id"], since="2000-01-01T00:00:00Z")
    assert not audit_items(api, admin, org_id=org["id"], until="2000-01-01T00:00:00Z")

    response = api.client.get(
        "/platform/audit-logs/summary",
        headers=admin,
        params={"org_id": org["id"], "days": 7},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 1
    assert body["action_types"] == 1
    assert body["by_action"] == [{"action": "platform.organization.hide", "count": 1}]


def test_listed_bootstrap_admins_are_active_users(
    api: ApiContext, bearer: Bearer
) -> None:
    admin = register_admin(api, bearer)
    listed = api.client.get("/platform/admins", headers=admin).json()
    with app.state.engine.begin() as connection:
        statuses = connection.execute(
            select(User.status).where(User.id.in_([item["user_id"] for item in listed]))
        ).scalars()
        assert all(status == "active" for status in statuses)


def test_verifying_a_tax_code_verified_elsewhere_is_a_conflict(
    api: ApiContext, bearer: Bearer
) -> None:
    owner = bearer(api.register("owner")["tokens"]["access_token"])
    tax_code = f"01{api.tag[:8].translate(str.maketrans('abcdef', '123456'))}"
    legal = {**LEGAL, "tax_code": tax_code}
    first = create_org(api, owner, **legal)
    second = create_org(api, owner, **{**legal, "name": f"CLB khac {api.tag}"})
    admin = register_admin(api, bearer)
    verify(api, admin, first["id"])

    response = api.client.patch(
        f"/platform/organizations/{second['id']}/verification",
        headers=admin,
        json={"status": "verified"},
    )

    assert response.status_code == 409, response.text
    assert response.json()["detail"] == "tax_code_verified_elsewhere"
    detail = api.client.get(f"/platform/organizations/{second['id']}", headers=admin)
    assert detail.json()["legal_status"] == "none"
