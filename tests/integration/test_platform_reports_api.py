"""Integration tests for reports: filing them and working the platform queue."""

from collections.abc import Callable

from tests.conftest import ApiContext
from tests.integration.test_platform_admin_api import create_org, register_admin
from tests.post_helpers import created, join, open_org

Bearer = Callable[[str], dict[str, str]]


def report(
    api: ApiContext, headers: dict[str, str], kind: str, target: str, **extra: str
) -> tuple[int, dict]:
    response = api.client.post(
        "/reports",
        headers=headers,
        json={"target_type": kind, "target_id": target, "reason": "spam", **extra},
    )
    return response.status_code, response.json()


def test_people_report_an_organization_and_the_team_resolves_it(
    api: ApiContext, bearer: Bearer
) -> None:
    owner = bearer(api.register("owner")["tokens"]["access_token"])
    org = create_org(api, owner)
    first = bearer(api.register("first")["tokens"]["access_token"])
    second = bearer(api.register("second")["tokens"]["access_token"])

    code, body = report(api, first, "organization", org["id"], details="Lua dao")
    assert code == 201, body
    assert body["status"] == "open"
    assert report(api, second, "organization", org["id"])[0] == 201
    # One open report per person and target.
    code, body = report(api, first, "organization", org["id"])
    assert (code, body["detail"]) == (409, "report_already_open")
    # Nobody reports their own organization.
    code, body = report(api, owner, "organization", org["id"])
    assert (code, body["detail"]) == (409, "report_own_content")

    admin = register_admin(api, bearer)
    queue = api.client.get(
        "/platform/reports", headers=admin, params={"org_id": org["id"]}
    )
    assert queue.status_code == 200, queue.text
    items = queue.json()["items"]
    assert len(items) == 2
    assert items[0]["target_label"] == org["name"]
    assert items[0]["open_on_target"] == 2

    detail = api.client.get(f"/platform/organizations/{org['id']}", headers=admin)
    assert detail.json()["open_reports"] == 2

    decided = api.client.post(
        f"/platform/reports/{items[0]['id']}/resolve",
        headers=admin,
        json={"note": "Da an to chuc"},
    )
    assert decided.status_code == 200, decided.text
    # Both reports on the same target close together.
    assert decided.json()["closed"] == 2

    again = api.client.post(
        f"/platform/reports/{items[1]['id']}/dismiss", headers=admin, json={}
    )
    assert again.json()["detail"] == "report_already_handled"

    handled = api.client.get(
        "/platform/reports",
        headers=admin,
        params={"org_id": org["id"], "state": "resolved"},
    )
    assert handled.json()["items"][0]["resolution_note"] == "Da an to chuc"


def test_member_posts_need_membership_to_report(
    api: ApiContext, bearer: Bearer
) -> None:
    owner = bearer(api.register("powner")["tokens"]["access_token"])
    slug = open_org(api, owner)
    post = created(api, owner, slug, visibility="members")
    outsider = bearer(api.register("outsider")["tokens"]["access_token"])

    code, body = report(api, outsider, "post", post["id"])
    assert (code, body["detail"]) == (404, "report_target_not_found")

    join(api, slug, outsider)
    code, body = report(api, outsider, "post", post["id"])
    assert code == 201, body


def test_reports_need_a_known_reason_and_the_queue_needs_permission(
    api: ApiContext, bearer: Bearer
) -> None:
    owner = bearer(api.register("rowner")["tokens"]["access_token"])
    org = create_org(api, owner)
    someone = bearer(api.register("rsomeone")["tokens"]["access_token"])

    response = api.client.post(
        "/reports",
        headers=someone,
        json={"target_type": "organization", "target_id": org["id"], "reason": "x"},
    )
    assert response.status_code == 422
    assert api.client.get("/platform/reports", headers=someone).status_code == 403
