"""Privacy of the member list, and certificates around cancellations and revocations."""

from tests.activity_helpers import make_org, published, sign_up, user
from tests.attendance_helpers import attended_activity
from tests.conftest import ApiContext
from tests.role_helpers import Bearer, team


def test_member_list_still_has_no_contact_details(
    api: ApiContext, bearer: Bearer
) -> None:
    slug, owner, _, member_id = team(api, bearer)

    items = api.client.get(f"/organizations/{slug}/members", headers=owner).json()[
        "items"
    ]

    member = next(item for item in items if item["user_id"] == member_id)
    assert "email" not in member
    assert "phone" not in member
    assert "date_of_birth" not in member


def test_cancelling_never_certifies_people_who_did_not_attend(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "owner")
    volunteer, _ = user(api, bearer, "volunteer")
    activity = published(api, owner, make_org(api, owner))
    sign_up(api, volunteer, activity["id"])
    api.client.post(f"/activities/{activity['id']}/cancel", headers=owner)

    issued = api.client.post(
        f"/activities/{activity['id']}/certificates", headers=owner
    )

    assert issued.json() == {"issued": 0}


def test_an_open_activity_still_waits_before_issuing(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "owner")
    activity = published(api, owner, make_org(api, owner))

    issued = api.client.post(
        f"/activities/{activity['id']}/certificates", headers=owner
    )

    assert issued.status_code == 409
    assert issued.json()["detail"] == "activity_not_completed"


def test_a_revoked_certificate_leaves_my_registrations(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "owner")
    volunteer, _ = user(api, bearer, "volunteer")
    activity = attended_activity(api, owner, volunteer)
    path = f"/activities/{activity['id']}/certificates"
    api.client.post(path, headers=owner)
    certificate = api.client.get(path, headers=owner).json()["items"][0]

    api.client.post(
        f"/certificates/{certificate['id']}/revoke",
        headers=owner,
        json={"reason": "Cap nham nguoi"},
    )

    mine = api.client.get("/registrations/mine", headers=volunteer).json()
    assert mine[0]["certificate_serial"] is None
