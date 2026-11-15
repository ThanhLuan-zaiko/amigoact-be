import uuid
from decimal import Decimal

from sqlalchemy import insert

from src.app import app
from src.models.attendance import VolunteerHourLedger
from tests.activity_helpers import Bearer, make_org, user
from tests.attendance_helpers import attended_activity
from tests.conftest import ApiContext
from tests.hour_stats_helpers import (
    org_id_of,
    org_stats,
    org_stats_body,
    org_stats_path,
)
from tests.role_helpers import give, new_role, team


def test_org_stats_need_the_hours_permission(api: ApiContext, bearer: Bearer) -> None:
    slug, owner, member, member_id = team(api, bearer)
    stranger, _ = user(api, bearer, "stranger")
    # Creating activities is a different permission and does not open the hours.
    role = new_role(api, slug, owner, "Dieu phoi", "activities.create")
    give(api, slug, owner, member_id, role["id"])

    as_member = org_stats(api, member, slug)
    as_stranger = org_stats(api, stranger, slug)
    anonymous = api.client.get(org_stats_path(slug))
    missing = org_stats(api, owner, "khong-co-to-chuc-nay")

    assert as_member.status_code == 403
    assert as_member.json()["detail"] == "organization_forbidden"
    assert as_stranger.json()["detail"] == "organization_forbidden"
    assert anonymous.status_code == 401
    assert missing.json()["detail"] == "organization_not_found"


def test_org_stats_only_count_their_own_organization(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "owner")
    other_owner, _ = user(api, bearer, "other")
    volunteer, _ = user(api, bearer, "volunteer")
    slug = make_org(api, owner)
    mine = attended_activity(api, owner, volunteer, slug)
    attended_activity(api, other_owner, volunteer)

    body = org_stats_body(api, owner, slug)

    assert body["totals"]["total"] == 4.5
    assert [item["activity_id"] for item in body["by_activity"]] == [mine["id"]]
    assert body["attendance"]["attended"] == 1


def test_org_stats_match_the_activity_report_and_skip_unapproved_rows(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "owner")
    volunteer, volunteer_id = user(api, bearer, "volunteer")
    slug = make_org(api, owner)
    activity = attended_activity(api, owner, volunteer, slug)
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

    report = api.client.get(f"/activities/{activity['id']}/hours", headers=owner)
    body = org_stats_body(api, owner, slug)

    assert body["totals"]["total"] == sum(item["hours"] for item in report.json())
    assert body["top_volunteers"] == [
        {
            "user_id": volunteer_id,
            "full_name": body["top_volunteers"][0]["full_name"],
            "hours": 4.5,
        }
    ]
