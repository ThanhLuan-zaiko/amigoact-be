from datetime import UTC, datetime

import pytest

from tests.activity_helpers import (
    Bearer,
    first_error,
    make_org,
    published,
    sign_up,
    user,
)
from tests.attendance_helpers import check_in, complete, open_session
from tests.conftest import ApiContext
from tests.hour_stats_helpers import move_start, org_stats, org_stats_body
from tests.role_helpers import give, new_role, team


def test_owner_sees_hours_by_activity_and_volunteer(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "owner")
    first, first_id = user(api, bearer, "first")
    second, second_id = user(api, bearer, "second")
    absent, _ = user(api, bearer, "absent")
    slug = make_org(api, owner)
    activity = published(api, owner, slug, hours_awarded="4.5")
    for person in (first, second, absent):
        sign_up(api, person, activity["id"])
    session = open_session(api, owner, activity["id"])
    for person in (first, second):
        check_in(api, person, token=session["qr_token"])
    complete(api, owner, activity["id"])
    adjusted = api.client.post(
        f"/activities/{activity['id']}/hour-adjustments",
        headers=owner,
        json={"user_id": second_id, "delta_hours": "-1", "reason": "Ve som"},
    )
    assert adjusted.status_code == 204

    body = org_stats_body(api, owner, slug)

    assert body["totals"] == {
        "total": 8.0,
        "awarded": 9.0,
        "adjusted": -1.0,
        "adjustments": 1,
        "activities": 1,
        "volunteers": 2,
    }
    assert body["by_activity"] == [
        {"activity_id": activity["id"], "title": activity["title"], "hours": 8.0}
    ]
    assert body["other_activities"] == 0
    assert [item["user_id"] for item in body["top_volunteers"]] == [
        first_id,
        second_id,
    ]
    assert [item["hours"] for item in body["top_volunteers"]] == [4.5, 3.5]
    assert body["series"][-1] == {
        "period": body["series"][-1]["period"],
        "awarded": 9.0,
        "adjusted": -1.0,
    }
    assert body["attendance"] == {"attended": 2, "absent": 1, "rate": 0.6667}


def test_member_with_the_hours_permission_can_read(
    api: ApiContext, bearer: Bearer
) -> None:
    slug, owner, member, member_id = team(api, bearer)
    role = new_role(api, slug, owner, "Thu ky", "attendance.hours")
    assert give(api, slug, owner, member_id, role["id"]).status_code == 200

    response = org_stats(api, member, slug)

    assert response.status_code == 200
    assert response.json()["totals"]["total"] == 0
    assert response.json()["attendance"]["rate"] is None


def test_week_bucket_and_time_range(api: ApiContext, bearer: Bearer) -> None:
    owner, _ = user(api, bearer, "owner")
    volunteer, _ = user(api, bearer, "volunteer")
    slug = make_org(api, owner)
    activity = published(api, owner, slug, hours_awarded="3")
    sign_up(api, volunteer, activity["id"])
    session = open_session(api, owner, activity["id"])
    check_in(api, volunteer, token=session["qr_token"])
    complete(api, owner, activity["id"])
    move_start(activity["id"], datetime(2026, 3, 10, 3, tzinfo=UTC))
    march = {"from": "2026-03-01", "to": "2026-03-15"}

    weeks = org_stats_body(api, owner, slug, bucket="week", **march)
    april = org_stats_body(api, owner, slug, **{"from": "2026-04-01"})

    assert [point["period"] for point in weeks["series"]] == [
        "2026-02-23",
        "2026-03-02",
        "2026-03-09",
    ]
    assert weeks["series"][2]["awarded"] == 3.0
    assert weeks["attendance"]["attended"] == 1
    assert april["totals"]["total"] == 0
    assert april["by_activity"] == []


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"from": "2026-05-02", "to": "2026-05-01"}, ("to", "range_invalid")),
        ({"from": "2026-13-01"}, ("from", "date_invalid")),
        ({"bucket": "day"}, ("bucket", "literal_error")),
    ],
)
def test_bad_query_is_refused(
    api: ApiContext,
    bearer: Bearer,
    params: dict[str, str],
    expected: tuple[str, str],
) -> None:
    owner, _ = user(api, bearer, "owner")
    slug = make_org(api, owner)

    response = org_stats(api, owner, slug, **params)

    assert response.status_code == 422
    assert first_error(response.json()) == expected
