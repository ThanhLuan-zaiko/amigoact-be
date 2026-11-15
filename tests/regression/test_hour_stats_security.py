import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import insert

from src.app import app
from src.models.attendance import VolunteerHourLedger
from tests.activity_helpers import Bearer, user
from tests.attendance_helpers import attended_activity
from tests.conftest import ApiContext
from tests.hour_stats_helpers import STATS_PATH, move_start, org_id_of, stats_body


def test_stats_require_a_login(api: ApiContext) -> None:
    response = api.client.get(STATS_PATH)

    assert response.status_code == 401


def test_stats_total_matches_the_hours_page(api: ApiContext, bearer: Bearer) -> None:
    owner, _ = user(api, bearer, "owner")
    volunteer, volunteer_id = user(api, bearer, "volunteer")
    activity = attended_activity(api, owner, volunteer)
    api.client.post(
        f"/activities/{activity['id']}/hour-adjustments",
        headers=owner,
        json={"user_id": volunteer_id, "delta_hours": "0.75", "reason": "O lai don"},
    )

    mine = api.client.get("/hours/mine", headers=volunteer).json()
    body = stats_body(api, volunteer)

    assert body["totals"]["total"] == mine["total"] == 5.25
    assert sum(p["awarded"] + p["adjusted"] for p in body["series"]) == 5.25


def test_stats_never_show_other_people_hours(api: ApiContext, bearer: Bearer) -> None:
    owner, _ = user(api, bearer, "owner")
    volunteer, _ = user(api, bearer, "volunteer")
    stranger, _ = user(api, bearer, "stranger")
    activity = attended_activity(api, owner, volunteer)

    body = stats_body(api, stranger, org=org_id_of(api, activity))

    assert body["totals"]["total"] == 0
    assert body["by_organization"] == []


def test_pending_and_rejected_entries_are_not_counted(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "owner")
    volunteer, volunteer_id = user(api, bearer, "volunteer")
    activity = attended_activity(api, owner, volunteer)
    with app.state.engine.begin() as connection:
        for state in ("pending", "rejected"):
            connection.execute(
                insert(VolunteerHourLedger).values(
                    entry_id=uuid.uuid7(),
                    student_id=uuid.UUID(volunteer_id),
                    activity_id=uuid.UUID(activity["id"]),
                    org_id=uuid.UUID(org_id_of(api, activity)),
                    source="manual",
                    hours=Decimal(10),
                    status=state,
                )
            )

    body = stats_body(api, volunteer)

    assert body["totals"]["total"] == 4.5


def test_periods_follow_vietnam_time(api: ApiContext, bearer: Bearer) -> None:
    owner, _ = user(api, bearer, "owner")
    volunteer, _ = user(api, bearer, "volunteer")
    activity = attended_activity(api, owner, volunteer)
    # 18:00 UTC on 28 February is 01:00 on 1 March in Vietnam.
    move_start(activity["id"], datetime(2026, 2, 28, 18, tzinfo=UTC))

    body = stats_body(api, volunteer, **{"from": "2026-02-01", "to": "2026-03-31"})

    assert body["series"] == [
        {"period": "2026-02-01", "awarded": 0.0, "adjusted": 0.0},
        {"period": "2026-03-01", "awarded": 4.5, "adjusted": 0.0},
    ]
    assert body["attendance"]["attended"] == 1
