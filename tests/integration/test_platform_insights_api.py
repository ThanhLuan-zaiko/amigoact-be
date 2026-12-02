"""Integration tests for trends, sorting, exports, system health, quick search,
and timed grants."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from tests.conftest import ApiContext
from tests.integration.test_platform_admin_api import create_org, register_admin

Bearer = Callable[[str], dict[str, str]]


def test_trends_compare_two_windows_and_fill_every_day(
    api: ApiContext, bearer: Bearer
) -> None:
    admin = register_admin(api, bearer)
    create_org(api, admin)

    response = api.client.get(
        "/platform/stats/trends", headers=admin, params={"days": 7}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body["by_day"]) == 7
    assert body["organizations"]["current"] >= 1
    assert body["users"]["current"] >= 1
    assert (
        sum(day["organizations"] for day in body["by_day"])
        == (body["organizations"]["current"])
    )
    stats = api.client.get("/platform/stats", headers=admin).json()
    assert {"users_suspended", "reports_open"} <= stats.keys()


def test_organizations_sort_and_filter_by_type_and_date(
    api: ApiContext, bearer: Bearer
) -> None:
    admin = register_admin(api, bearer)
    small = create_org(api, admin, name=f"A nho {api.tag}", org_type="club")
    create_org(api, admin, name=f"B lon {api.tag}")

    def names(**params: str) -> list[str]:
        response = api.client.get(
            "/platform/organizations", headers=admin, params={"q": api.tag, **params}
        )
        assert response.status_code == 200, response.text
        return [item["name"] for item in response.json()["items"]]

    assert names(sort="name", dir="asc")[0].startswith("A nho")
    assert names(sort="name", dir="desc")[0].startswith("B lon")
    assert names(org_type="club") == [small["name"]]
    today = datetime.now(UTC).date().isoformat()
    tomorrow = (datetime.now(UTC) + timedelta(days=2)).date().isoformat()
    assert names(created_from=tomorrow) == []
    assert len(names(created_to=tomorrow)) == 2
    bad = api.client.get(
        "/platform/organizations",
        headers=admin,
        params={"created_from": tomorrow, "created_to": today},
    )
    assert bad.status_code == 422


def test_exports_are_csv_and_audited(api: ApiContext, bearer: Bearer) -> None:
    admin = register_admin(api, bearer)
    org = create_org(api, admin)

    response = api.client.get(
        "/platform/organizations/export", headers=admin, params={"q": api.tag}
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/csv")
    lines = response.text.lstrip(chr(0xFEFF)).splitlines()
    assert lines[0].startswith("name,slug,org_type")
    assert org["slug"] in lines[1]

    logs = api.client.get(
        "/platform/audit-logs/export",
        headers=admin,
        params={"action": "platform.export"},
    )
    assert logs.status_code == 200, logs.text
    assert "platform.export" in logs.text


def test_system_health_and_quick_search(api: ApiContext, bearer: Bearer) -> None:
    admin = register_admin(api, bearer)
    org = create_org(api, admin)

    health = api.client.get("/platform/system", headers=admin)
    assert health.status_code == 200, health.text
    assert health.json()["database_ok"] is True
    assert health.json()["database_size_bytes"] > 0

    found = api.client.get("/platform/search", headers=admin, params={"q": api.tag})
    assert found.status_code == 200, found.text
    assert org["id"] in [item["id"] for item in found.json()["organizations"]]
    assert api.email("platform-admin") in [
        item["email"] for item in found.json()["users"]
    ]
    # Search runs from the first typed character; only an empty query is refused.
    first = api.client.get("/platform/search", headers=admin, params={"q": "C"})
    assert first.status_code == 200, first.text
    empty = api.client.get("/platform/search", headers=admin, params={"q": ""})
    assert empty.status_code == 422


def test_grants_can_end_and_list_last_login(api: ApiContext, bearer: Bearer) -> None:
    admin = register_admin(api, bearer)
    api.register("timed")
    ends = (datetime.now(UTC) + timedelta(days=7)).isoformat()

    response = api.client.post(
        "/platform/admins",
        headers=admin,
        json={
            "email": api.email("timed"),
            "role": "platform_moderator",
            "expires_at": ends,
        },
    )
    assert response.status_code == 201, response.text
    assert response.json()["expires_at"] is not None

    roster = api.client.get("/platform/admins", headers=admin).json()
    me = next(item for item in roster if item["email"] == api.email("platform-admin"))
    assert "last_login_at" in me

    past = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    api.register("late")
    late = api.client.post(
        "/platform/admins",
        headers=admin,
        json={
            "email": api.email("late"),
            "role": "platform_moderator",
            "expires_at": past,
        },
    )
    assert late.status_code == 422
    assert late.json()["detail"][0]["type"] == "expires_at_past"
