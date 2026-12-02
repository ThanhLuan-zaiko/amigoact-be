"""Regression tests for bulk moderation and profile reports."""

from collections.abc import Callable

from tests.conftest import ApiContext
from tests.integration.test_platform_admin_api import create_org, register_admin

Bearer = Callable[[str], dict[str, str]]


def test_bulk_suspend_without_a_reason_changes_nothing(
    api: ApiContext, bearer: Bearer
) -> None:
    owner = bearer(api.register("rowner")["tokens"]["access_token"])
    org = create_org(api, owner)
    admin = register_admin(api, bearer)

    response = api.client.post(
        "/platform/organizations/bulk",
        headers=admin,
        json={"action": "suspend", "org_ids": [org["id"]]},
    )

    assert response.status_code == 422
    assert response.json()["detail"][0]["type"] == "string_too_short"
    detail = api.client.get(f"/platform/organizations/{org['id']}", headers=admin)
    assert detail.json()["status"] == "active"


def test_bulk_needs_platform_access_and_a_short_list(
    api: ApiContext, bearer: Bearer
) -> None:
    someone = bearer(api.register("plain")["tokens"]["access_token"])
    body = {"action": "unhide", "org_ids": ["018f0000-0000-7000-8000-000000000099"]}
    assert (
        api.client.post(
            "/platform/organizations/bulk", headers=someone, json=body
        ).status_code
        == 403
    )
    admin = register_admin(api, bearer)
    too_many = {"action": "unhide", "org_ids": [body["org_ids"][0]] * 51}
    response = api.client.post(
        "/platform/organizations/bulk", headers=admin, json=too_many
    )
    assert response.status_code == 422


def test_a_private_profile_cannot_be_reported(api: ApiContext, bearer: Bearer) -> None:
    hidden = api.register("private")
    target = bearer(hidden["tokens"]["access_token"])
    changed = api.client.patch(
        "/account/me", headers=target, json={"profile_visibility": "private"}
    )
    assert changed.status_code == 200, changed.text
    reader = bearer(api.register("looker")["tokens"]["access_token"])

    response = api.client.post(
        "/reports",
        headers=reader,
        json={
            "target_type": "user",
            "target_id": hidden["user"]["id"],
            "reason": "spam",
        },
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "report_target_not_found"
