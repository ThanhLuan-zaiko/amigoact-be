"""Organization exports stay with managers, hold no contact details, and are safe to
open in a spreadsheet."""

import uuid

from tests.activity_helpers import Bearer, make_org, published, sign_up, user
from tests.attendance_helpers import attended_activity
from tests.conftest import ApiContext
from tests.role_helpers import give, new_role, team


def test_exports_need_the_matching_permission(api: ApiContext, bearer: Bearer) -> None:
    slug, owner, member, member_id = team(api, bearer)
    stranger, _ = user(api, bearer, "stranger")
    activity = published(api, owner, slug)
    # Creating activities is a different permission and opens neither export.
    role = new_role(api, slug, owner, "Dieu phoi", "activities.create")
    give(api, slug, owner, member_id, role["id"])
    registrations = f"/activities/{activity['id']}/registrations/export"
    hours = f"/organizations/{slug}/hours/export"

    for path in (registrations, hours):
        assert api.client.get(path, headers=member).status_code == 403
        assert api.client.get(path, headers=stranger).status_code == 403
        assert api.client.get(path).status_code == 401
    missing = api.client.get(
        f"/activities/{uuid.uuid7()}/registrations/export", headers=owner
    )
    assert missing.json()["detail"] == "activity_not_found"


def test_exports_open_with_their_own_permission(
    api: ApiContext, bearer: Bearer
) -> None:
    slug, owner, member, member_id = team(api, bearer)
    activity = published(api, owner, slug)
    role = new_role(
        api, slug, owner, "Thu ky", "activities.registrations", "attendance.hours"
    )
    give(api, slug, owner, member_id, role["id"])

    registrations = api.client.get(
        f"/activities/{activity['id']}/registrations/export", headers=member
    )
    hours = api.client.get(f"/organizations/{slug}/hours/export", headers=member)

    assert registrations.status_code == 200
    assert hours.status_code == 200


def test_exports_hold_names_but_no_email(api: ApiContext, bearer: Bearer) -> None:
    owner, _ = user(api, bearer, "owner")
    volunteer, _ = user(api, bearer, "volunteer")
    slug = make_org(api, owner)
    activity = attended_activity(api, owner, volunteer, slug)

    bodies = [
        api.client.get(
            f"/activities/{activity['id']}/registrations/export", headers=owner
        ).text,
        api.client.get(f"/organizations/{slug}/hours/export", headers=owner).text,
    ]

    for body in bodies:
        assert "Test User" in body
        assert "@example.com" not in body


def test_a_formula_in_a_name_is_neutralised(api: ApiContext, bearer: Bearer) -> None:
    owner, _ = user(api, bearer, "owner")
    body = api.register("formula", full_name="=HYPERLINK(Nguyen)")
    volunteer = bearer(body["tokens"]["access_token"])
    activity = published(api, owner, make_org(api, owner))
    sign_up(api, volunteer, activity["id"])

    export = api.client.get(
        f"/activities/{activity['id']}/registrations/export", headers=owner
    ).text

    assert "'=HYPERLINK(Nguyen)" in export
    assert "\n=HYPERLINK" not in export
