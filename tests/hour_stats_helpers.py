"""Shared steps for the hour statistics tests."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import update

from src.app import app
from src.models.activities import Activity
from tests.activity_helpers import Headers
from tests.conftest import ApiContext

STATS_PATH = "/hours/mine/stats"


def stats(api: ApiContext, headers: Headers, **params: str) -> Any:
    return api.client.get(STATS_PATH, headers=headers, params=params)


def stats_body(api: ApiContext, headers: Headers, **params: str) -> dict[str, Any]:
    response = stats(api, headers, **params)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def move_start(activity_id: str, moment: datetime) -> None:
    """Place a finished activity on a given day, so its hours fall in that period."""
    with app.state.engine.begin() as connection:
        connection.execute(
            update(Activity)
            .where(Activity.id == uuid.UUID(activity_id))
            .values(start_at=moment)
        )


def org_id_of(api: ApiContext, activity: dict[str, Any]) -> str:
    """Activity bodies carry the slug, and the stats filter takes the id."""
    response = api.client.get(f"/organizations/{activity['organization_slug']}")
    assert response.status_code == 200, response.text
    org_id: str = response.json()["id"]
    return org_id


def org_stats_path(slug: str) -> str:
    return f"/organizations/{slug}/hours/stats"


def org_stats(api: ApiContext, headers: Headers, slug: str, **params: str) -> Any:
    return api.client.get(org_stats_path(slug), headers=headers, params=params)


def org_stats_body(
    api: ApiContext, headers: Headers, slug: str, **params: str
) -> dict[str, Any]:
    response = org_stats(api, headers, slug, **params)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body
