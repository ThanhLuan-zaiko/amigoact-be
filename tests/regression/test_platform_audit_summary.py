"""Regression tests for the audit log summary window.

The summary must count only rows inside its UTC window: rows older than the
window must not leak into the totals, and days without any row must stay in
the series with a zero count. These tests lock in those semantics.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import insert, select

from src.app import app
from src.models.organizations import Role
from src.models.platform import AccessAuditLog, PlatformUserRole
from tests.conftest import ApiContext

Bearer = Callable[[str], dict[str, str]]


def admin_headers(api: ApiContext, bearer: Bearer) -> dict[str, str]:
    admin = api.register("platform-admin")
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
    return bearer(admin["tokens"]["access_token"])


def insert_marker(action: str, occurred_at: datetime) -> None:
    with app.state.engine.begin() as connection:
        connection.execute(
            insert(AccessAuditLog).values(
                log_id=uuid.uuid7(),
                occurred_at=occurred_at,
                action=action,
                result="allowed",
            )
        )


def test_summary_counts_only_rows_inside_the_window(
    api: ApiContext, bearer: Bearer
) -> None:
    headers = admin_headers(api, bearer)
    now = datetime.now(UTC)
    insert_marker("test.marker.recent", now)
    two_days_ago = now - timedelta(days=2)
    insert_marker("test.marker.two_days_ago", two_days_ago)
    insert_marker("test.marker.old", now - timedelta(days=100))

    response = api.client.get(
        "/platform/audit-logs/summary", headers=headers, params={"days": 7}
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["days"] == 7
    assert len(body["by_day"]) == 7
    assert body["by_day"][-1]["day"] == now.date().isoformat()
    assert sum(row["count"] for row in body["by_day"]) == body["total"]

    actions = {row["action"] for row in body["by_action"]}
    assert "test.marker.old" not in actions
    assert len(body["by_action"]) <= 8
    counts = [row["count"] for row in body["by_action"]]
    assert counts == sorted(counts, reverse=True)

    per_day = {row["day"]: row["count"] for row in body["by_day"]}
    assert per_day[two_days_ago.date().isoformat()] >= 1
    assert body["by_day"][-1]["count"] >= 1


def test_summary_rejects_a_shorter_than_one_day_window(
    api: ApiContext, bearer: Bearer
) -> None:
    headers = admin_headers(api, bearer)

    response = api.client.get(
        "/platform/audit-logs/summary", headers=headers, params={"days": 0}
    )

    assert response.status_code == 422
