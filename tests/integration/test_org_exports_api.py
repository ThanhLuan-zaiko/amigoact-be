"""CSV exports: an activity's registrations and an organization's volunteer hours."""

import csv
import io

from src.csv_export import BOM
from tests.activity_helpers import Bearer, make_org, published, sign_up, user
from tests.attendance_helpers import attended_activity
from tests.conftest import ApiContext

REGISTRATION_HEADER = [
    "full_name",
    "registration_status",
    "shift",
    "registered_at",
    "attendance",
    "activity_hours",
    "certificate_serial",
    "certificate_status",
]
HOURS_HEADER = [
    "full_name",
    "activities",
    "awarded_hours",
    "adjusted_hours",
    "total_hours",
]


def rows_of(body: str) -> list[list[str]]:
    assert body.startswith(BOM)
    return list(csv.reader(io.StringIO(body[1:])))


def test_registrations_export_lists_every_registration(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "owner")
    volunteer, _ = user(api, bearer, "volunteer")
    late, _ = user(api, bearer, "late")
    slug = make_org(api, owner)
    activity = attended_activity(api, owner, volunteer, slug)
    other = published(api, owner, slug, max_participants=1)
    sign_up(api, volunteer, other["id"])
    sign_up(api, late, other["id"])

    response = api.client.get(
        f"/activities/{activity['id']}/registrations/export", headers=owner
    )
    waitlist = api.client.get(
        f"/activities/{other['id']}/registrations/export", headers=owner
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert 'filename="registrations.csv"' in response.headers["content-disposition"]
    header, *lines = rows_of(response.text)
    assert header == REGISTRATION_HEADER
    assert len(lines) == 1
    assert lines[0][1:3] == ["attended", ""]
    assert lines[0][4:6] == ["verified", "4.50"]
    assert [line[1] for line in rows_of(waitlist.text)[1:]] == [
        "approved",
        "waitlisted",
    ]


def test_registrations_export_shows_issued_certificates(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "owner")
    volunteer, _ = user(api, bearer, "volunteer")
    activity = attended_activity(api, owner, volunteer)
    issued = api.client.post(
        f"/activities/{activity['id']}/certificates", headers=owner
    )
    assert issued.status_code in (200, 201), issued.text

    response = api.client.get(
        f"/activities/{activity['id']}/registrations/export", headers=owner
    )

    line = rows_of(response.text)[1]
    assert line[6].startswith("AMG-")
    assert line[7] == "issued"


def test_org_hours_export_sums_each_volunteer(api: ApiContext, bearer: Bearer) -> None:
    owner, _ = user(api, bearer, "owner")
    volunteer, _ = user(api, bearer, "volunteer")
    slug = make_org(api, owner)
    attended_activity(api, owner, volunteer, slug)
    attended_activity(api, owner, volunteer, slug)

    response = api.client.get(f"/organizations/{slug}/hours/export", headers=owner)

    assert response.status_code == 200
    assert 'filename="volunteer-hours-' in response.headers["content-disposition"]
    header, *lines = rows_of(response.text)
    assert header == HOURS_HEADER
    assert lines == [["Test User", "2", "9.00", "0", "9.00"]]


def test_org_hours_export_refuses_a_bad_range(api: ApiContext, bearer: Bearer) -> None:
    owner, _ = user(api, bearer, "owner")
    slug = make_org(api, owner)

    reversed_range = api.client.get(
        f"/organizations/{slug}/hours/export",
        headers=owner,
        params={"from": "2026-06-01", "to": "2026-01-01"},
    )
    not_a_date = api.client.get(
        f"/organizations/{slug}/hours/export", headers=owner, params={"from": "hom-qua"}
    )

    assert reversed_range.status_code == 422
    assert not_a_date.status_code == 422
