"""Regression tests for behavior the platform center must keep."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update

from src.app import app
from src.models.platform import AccessAuditLog, PlatformUserRole
from tests.conftest import ApiContext
from tests.integration.test_platform_admin_api import create_org, register_admin

Bearer = Callable[[str], dict[str, str]]


def test_export_route_is_not_read_as_an_organization_id(
    api: ApiContext, bearer: Bearer
) -> None:
    """/platform/organizations/{org_id} once swallowed the export path with a 422."""
    admin = register_admin(api, bearer)
    response = api.client.get("/platform/organizations/export", headers=admin)
    assert response.status_code == 200


def test_exported_names_cannot_run_as_formulas(api: ApiContext, bearer: Bearer) -> None:
    admin = register_admin(api, bearer)
    create_org(api, admin, name=f"=HYPERLINK clb {api.tag}")
    response = api.client.get(
        "/platform/organizations/export", headers=admin, params={"q": api.tag}
    )
    assert "'=HYPERLINK" in response.text


def test_denied_platform_calls_are_logged_once_per_window(
    api: ApiContext, bearer: Bearer
) -> None:
    body = api.register("curious")
    headers = bearer(body["tokens"]["access_token"])
    for _ in range(3):
        assert api.client.get("/platform/stats", headers=headers).status_code == 403
    with app.state.engine.connect() as connection:
        count = connection.scalar(
            select(func.count())
            .select_from(AccessAuditLog)
            .where(
                AccessAuditLog.actor_id == body["user"]["id"],
                AccessAuditLog.action == "platform.access.denied",
                AccessAuditLog.result == "denied",
            )
        )
    assert count == 1


def test_an_expired_grant_does_not_block_a_new_one(
    api: ApiContext, bearer: Bearer
) -> None:
    """The expired row keeps the (user, role) key; granting again must replace it."""
    admin = register_admin(api, bearer)
    target = api.register("again")["user"]["id"]
    payload = {"email": api.email("again"), "role": "platform_moderator"}
    assert (
        api.client.post("/platform/admins", headers=admin, json=payload).status_code
        == 201
    )
    with app.state.engine.begin() as connection:
        connection.execute(
            update(PlatformUserRole)
            .where(PlatformUserRole.user_id == target)
            .values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
        )
    response = api.client.post("/platform/admins", headers=admin, json=payload)
    assert response.status_code == 201, response.text
