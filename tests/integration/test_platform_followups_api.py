"""Integration tests for bulk moderation, comment and profile reports, and
reminders before a timed platform grant ends."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update

from src.app import app
from src.models.notifications import Notification
from src.models.platform import PlatformUserRole
from tests.conftest import ApiContext
from tests.integration.test_platform_admin_api import LEGAL, create_org, register_admin
from tests.post_helpers import comment, created, open_org

Bearer = Callable[[str], dict[str, str]]


def test_bulk_hide_goes_through_each_and_reports_failures(
    api: ApiContext, bearer: Bearer
) -> None:
    owner = bearer(api.register("bulkowner")["tokens"]["access_token"])
    first = create_org(api, owner, name=f"CLB mot {api.tag}")
    second = create_org(api, owner, name=f"CLB hai {api.tag}")
    admin = register_admin(api, bearer)
    reason = "Dang xem xet bao cao vi pham"
    api.client.post(
        f"/platform/organizations/{second['id']}/hide",
        headers=admin,
        json={"reason": reason},
    )

    response = api.client.post(
        "/platform/organizations/bulk",
        headers=admin,
        json={
            "action": "hide",
            "org_ids": [first["id"], second["id"]],
            "reason": reason,
        },
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["succeeded"], body["failed"]) == (1, 1)
    by_id = {item["org_id"]: item for item in body["results"]}
    assert by_id[first["id"]]["ok"] is True
    assert by_id[second["id"]]["code"] == "organization_already_hidden"
    detail = api.client.get(f"/platform/organizations/{first['id']}", headers=admin)
    assert detail.json()["platform_hidden"] is True


def test_bulk_verify_needs_complete_legal_details(
    api: ApiContext, bearer: Bearer
) -> None:
    owner = bearer(api.register("verifyowner")["tokens"]["access_token"])
    ready = create_org(api, owner, name=f"CLB du {api.tag}", **LEGAL)
    bare = create_org(api, owner, name=f"CLB thieu {api.tag}")
    admin = register_admin(api, bearer)

    response = api.client.post(
        "/platform/organizations/bulk",
        headers=admin,
        json={"action": "verify", "org_ids": [ready["id"], bare["id"]]},
    )

    codes = {item["org_id"]: item["code"] for item in response.json()["results"]}
    assert codes == {ready["id"]: None, bare["id"]: "legal_details_incomplete"}


def test_comments_and_profiles_can_be_reported(api: ApiContext, bearer: Bearer) -> None:
    owner_body = api.register("cowner")
    owner = bearer(owner_body["tokens"]["access_token"])
    slug = open_org(api, owner)
    post = created(api, owner, slug, visibility="public")
    said = comment(api, owner, post["id"], "Noi dung binh luan can xem xet")
    assert said.status_code == 201, said.text
    reader = bearer(api.register("creader")["tokens"]["access_token"])

    for kind, target in (
        ("comment", said.json()["id"]),
        ("user", owner_body["user"]["id"]),
    ):
        response = api.client.post(
            "/reports",
            headers=reader,
            json={"target_type": kind, "target_id": target, "reason": "harassment"},
        )
        assert response.status_code == 201, response.text

    admin = register_admin(api, bearer)
    queue = api.client.get(
        "/platform/reports", headers=admin, params={"target_type": "comment"}
    )
    item = next(i for i in queue.json()["items"] if i["target_id"] == said.json()["id"])
    assert item["context_id"] == post["id"]
    assert item["target_label"].startswith("Noi dung binh luan")
    people = api.client.get(
        "/platform/reports", headers=admin, params={"target_type": "user"}
    )
    assert owner_body["user"]["id"] in [i["target_id"] for i in people.json()["items"]]


def test_a_grant_ending_soon_is_reminded_once(api: ApiContext, bearer: Bearer) -> None:
    admin = register_admin(api, bearer)
    body = api.register("ending")
    ends = (datetime.now(UTC) + timedelta(days=5)).isoformat()
    granted = api.client.post(
        "/platform/admins",
        headers=admin,
        json={
            "email": api.email("ending"),
            "role": "platform_moderator",
            "expires_at": ends,
        },
    )
    assert granted.status_code == 201, granted.text
    headers = bearer(body["tokens"]["access_token"])

    def reminders() -> int:
        with app.state.engine.connect() as connection:
            return (
                connection.scalar(
                    select(func.count())
                    .select_from(Notification)
                    .where(
                        Notification.user_id == body["user"]["id"],
                        Notification.type == "platform_role_expiring",
                    )
                )
                or 0
            )

    api.client.get("/platform/access", headers=headers)
    assert reminders() == 0  # five days left is not yet "soon"

    with app.state.engine.begin() as connection:
        connection.execute(
            update(PlatformUserRole)
            .where(PlatformUserRole.user_id == body["user"]["id"])
            .values(expires_at=datetime.now(UTC) + timedelta(days=2))
        )
    for _ in range(2):
        assert api.client.get("/platform/access", headers=headers).status_code == 200
    assert reminders() == 1
