"""A platform-hidden organization must stay out of the public directory."""

from collections.abc import Callable

from sqlalchemy import insert, select

from src.app import app
from src.models.organizations import Organization, Role
from src.models.platform import PlatformUserRole
from tests.conftest import ORG_FIELDS, ApiContext

Bearer = Callable[[str], dict[str, str]]


def test_platform_hidden_organization_is_not_listed(
    api: ApiContext, bearer: Bearer
) -> None:
    owner_headers = bearer(api.register("owner")["tokens"]["access_token"])
    created = api.client.post(
        "/organizations",
        headers=owner_headers,
        json={**ORG_FIELDS, "name": f"CLB {api.tag}"},
    )
    assert created.status_code == 201, created.text
    org = created.json()

    admin = api.register("platform-admin")
    admin_headers = bearer(admin["tokens"]["access_token"])
    with app.state.engine.begin() as connection:
        role_id = connection.scalar(
            select(Role.id).where(Role.org_id.is_(None), Role.code == "platform_admin")
        )
        assert role_id is not None
        connection.execute(
            insert(PlatformUserRole).values(
                user_id=admin["user"]["id"], role_id=role_id
            )
        )
    hidden = api.client.post(
        f"/platform/organizations/{org['id']}/hide",
        headers=admin_headers,
        json={"reason": "Kiem tra hien thi cong khai"},
    )
    assert hidden.status_code == 200, hidden.text

    listed = api.client.get("/organizations", params={"q": api.tag})

    assert listed.status_code == 200
    assert all(item["id"] != org["id"] for item in listed.json()["items"])
    assert (
        app.state.engine.connect()
        .execute(
            select(Organization.platform_hidden).where(Organization.id == org["id"])
        )
        .scalar()
        is True
    )
