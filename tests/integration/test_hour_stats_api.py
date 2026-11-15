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
from tests.attendance_helpers import attended_activity, complete
from tests.conftest import ApiContext
from tests.hour_stats_helpers import move_start, org_id_of, stats, stats_body

MARCH_TENTH = datetime(2026, 3, 10, 3, tzinfo=UTC)


def test_stats_split_awarded_and_adjusted_hours(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "owner")
    volunteer, volunteer_id = user(api, bearer, "volunteer")
    activity = attended_activity(api, owner, volunteer)
    adjusted = api.client.post(
        f"/activities/{activity['id']}/hour-adjustments",
        headers=owner,
        json={"user_id": volunteer_id, "delta_hours": "-1.5", "reason": "Ve som"},
    )
    assert adjusted.status_code == 204

    body = stats_body(api, volunteer)

    assert body["bucket"] == "month"
    assert body["totals"] == {
        "total": 3.0,
        "awarded": 4.5,
        "adjusted": -1.5,
        "activities": 1,
        "organizations": 1,
    }
    assert body["series"][-1]["awarded"] == 4.5
    assert body["series"][-1]["adjusted"] == -1.5
    assert [item["hours"] for item in body["by_organization"]] == [3.0]
    assert body["by_organization"][0]["name"].startswith("CLB")
    assert body["other_organizations"] == 0
    assert body["by_term"][0]["hours"] == 3.0
    assert body["attendance"] == {"attended": 1, "absent": 0, "rate": 1.0}


def test_absent_registration_lowers_the_attendance_rate(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "owner")
    volunteer, _ = user(api, bearer, "volunteer")
    slug = make_org(api, owner)
    attended_activity(api, owner, volunteer, slug)
    missed = published(api, owner, slug, hours_awarded="2")
    sign_up(api, volunteer, missed["id"])
    complete(api, owner, missed["id"])

    body = stats_body(api, volunteer)

    assert body["attendance"] == {"attended": 1, "absent": 1, "rate": 0.5}
    assert body["totals"]["total"] == 4.5


def test_week_bucket_and_time_range(api: ApiContext, bearer: Bearer) -> None:
    owner, _ = user(api, bearer, "owner")
    volunteer, _ = user(api, bearer, "volunteer")
    activity = attended_activity(api, owner, volunteer)
    move_start(activity["id"], MARCH_TENTH)

    march = stats_body(api, volunteer, **{"from": "2026-03-01", "to": "2026-03-31"})
    weeks = stats_body(
        api, volunteer, bucket="week", **{"from": "2026-03-01", "to": "2026-03-31"}
    )
    april = stats_body(api, volunteer, **{"from": "2026-04-01", "to": "2026-04-30"})

    assert (march["start"], march["end"]) == ("2026-03-01", "2026-03-31")
    assert march["series"] == [
        {"period": "2026-03-01", "awarded": 4.5, "adjusted": 0.0}
    ]
    assert [point["period"] for point in weeks["series"]] == [
        "2026-02-23",
        "2026-03-02",
        "2026-03-09",
        "2026-03-16",
        "2026-03-23",
        "2026-03-30",
    ]
    assert weeks["series"][2]["awarded"] == 4.5
    assert april["totals"]["total"] == 0
    assert april["attendance"]["rate"] is None


def test_all_time_starts_at_the_first_entry(api: ApiContext, bearer: Bearer) -> None:
    owner, _ = user(api, bearer, "owner")
    volunteer, _ = user(api, bearer, "volunteer")
    activity = attended_activity(api, owner, volunteer)
    move_start(activity["id"], MARCH_TENTH)

    body = stats_body(api, volunteer)

    assert body["start"] == "2026-03-10"
    assert body["series"][0] == {
        "period": "2026-03-01",
        "awarded": 4.5,
        "adjusted": 0.0,
    }


def test_organization_filter(api: ApiContext, bearer: Bearer) -> None:
    owner, _ = user(api, bearer, "owner")
    other_owner, _ = user(api, bearer, "other")
    volunteer, _ = user(api, bearer, "volunteer")
    first = attended_activity(api, owner, volunteer)
    attended_activity(api, other_owner, volunteer)

    both = stats_body(api, volunteer)
    first_org = org_id_of(api, first)
    one = stats_body(api, volunteer, org=first_org)

    assert both["totals"]["organizations"] == 2
    assert both["totals"]["total"] == 9.0
    assert one["totals"]["total"] == 4.5
    assert [item["org_id"] for item in one["by_organization"]] == [first_org]


def test_new_volunteer_gets_empty_stats(api: ApiContext, bearer: Bearer) -> None:
    volunteer, _ = user(api, bearer, "volunteer")

    body = stats_body(api, volunteer)

    assert body["totals"]["total"] == 0
    assert len(body["series"]) == 1
    assert body["by_organization"] == []
    assert body["attendance"] == {"attended": 0, "absent": 0, "rate": None}


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"from": "2026-05-02", "to": "2026-05-01"}, ("to", "range_invalid")),
        ({"from": "2020-01-01", "to": "2026-05-01"}, ("from", "range_too_long")),
        ({"from": "2026-02-30"}, ("from", "date_invalid")),
        ({"to": "1763164800"}, ("to", "date_invalid")),
        ({"bucket": "year"}, ("bucket", "literal_error")),
        ({"org": "6f1c2a8e-0000-4000-8000-000000000000"}, ("org", "uuid_invalid")),
    ],
)
def test_bad_query_is_refused(
    api: ApiContext,
    bearer: Bearer,
    params: dict[str, str],
    expected: tuple[str, str],
) -> None:
    volunteer, _ = user(api, bearer, "volunteer")

    response = stats(api, volunteer, **params)

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"][0] == "query"
    assert first_error(response.json()) == expected
