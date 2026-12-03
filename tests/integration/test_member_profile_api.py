"""GET /organizations/{slug}/members/{user_id}: a member's profile and work."""

from typing import Any

from tests.activity_helpers import published, sign_up
from tests.attendance_helpers import check_in, complete, open_session
from tests.conftest import ApiContext
from tests.role_helpers import Bearer, Headers, give, join, new_role, person, team


def attended(api: ApiContext, owner: Headers, volunteer: Headers, slug: str) -> str:
    activity = published(api, owner, slug, hours_awarded="4.5")
    sign_up(api, volunteer, activity["id"])
    session = open_session(api, owner, activity["id"])
    check_in(api, volunteer, token=session["qr_token"])
    complete(api, owner, activity["id"])
    activity_id: str = activity["id"]
    return activity_id


def profile(api: ApiContext, slug: str, headers: Headers, user_id: str) -> Any:
    return api.client.get(f"/organizations/{slug}/members/{user_id}", headers=headers)


def test_owner_reads_contact_profile_and_work(api: ApiContext, bearer: Bearer) -> None:
    slug, owner, member, member_id = team(api, bearer)
    activity_id = attended(api, owner, member, slug)
    api.client.post(f"/activities/{activity_id}/certificates", headers=owner)

    response = profile(api, slug, owner, member_id)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["user_id"] == member_id
    assert body["role"] == "member"
    assert "@" in body["email"]
    assert {"phone", "date_of_birth", "gender", "address", "bio"} <= body.keys()
    assert body["interests"] == []
    assert body["stats"] == {"activities_attended": 1, "hours": 4.5, "certificates": 1}
    assert body["history_total"] == 1
    [row] = body["history"]
    assert row["activity_id"] == activity_id
    assert row["status"] == "attended"
    assert row["hours"] == 4.5
    assert row["certificate_serial"].startswith("AMG-")


def test_a_role_with_a_members_permission_reads_profiles(
    api: ApiContext, bearer: Bearer
) -> None:
    slug, owner, _, member_id = team(api, bearer)
    reviewer, reviewer_id = person(api, bearer, "reviewer")
    join(api, slug, reviewer)
    role = new_role(api, slug, owner, "Reviewers", "applications.review")
    assert give(api, slug, owner, reviewer_id, role["id"]).status_code == 200

    response = profile(api, slug, reviewer, member_id)

    assert response.status_code == 200
    assert response.json()["stats"]["activities_attended"] == 0


def test_plain_members_and_other_roles_are_refused(
    api: ApiContext, bearer: Bearer
) -> None:
    slug, owner, member, member_id = team(api, bearer)
    poster, poster_id = person(api, bearer, "poster")
    join(api, slug, poster)
    role = new_role(api, slug, owner, "Pinners", "posts.pin")
    give(api, slug, owner, poster_id, role["id"])

    plain = profile(api, slug, member, poster_id)
    pinner = profile(api, slug, poster, member_id)

    for response in (plain, pinner):
        assert response.status_code == 403
        assert response.json()["detail"] == "organization_forbidden"


def test_someone_outside_the_organization_is_not_found(
    api: ApiContext, bearer: Bearer
) -> None:
    slug, owner, _, _ = team(api, bearer)
    _, stranger_id = person(api, bearer, "stranger")

    response = profile(api, slug, owner, stranger_id)

    assert response.status_code == 404
    assert response.json()["detail"] == "member_not_found"
