"""A private profile must never leak its detail fields, in any part of the body."""

import json

from tests.activity_helpers import Bearer, user
from tests.conftest import ApiContext
from tests.post_helpers import open_org


def test_private_profile_leaks_nothing_of_the_details(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, owner_id = user(api, bearer, "leakowner")
    viewer, _ = user(api, bearer, "leakviewer")
    slug = open_org(api, owner)
    response = api.client.patch(
        "/account/me",
        headers=owner,
        json={
            "bio": "SECRETBIO-xyz",
            "interests": ["secretinterest"],
            "profile_visibility": "private",
        },
    )
    assert response.status_code == 200

    response = api.client.get(f"/users/{owner_id}", headers=viewer)

    assert response.status_code == 200
    raw = json.dumps(response.json())
    assert "SECRETBIO-xyz" not in raw
    assert "secretinterest" not in raw
    assert slug not in raw


def test_changing_back_to_public_restores_the_details(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, owner_id = user(api, bearer, "leaktoggle")
    viewer, _ = user(api, bearer, "leaktoggleview")
    api.client.patch(
        "/account/me",
        headers=owner,
        json={"bio": "Mo lai", "profile_visibility": "private"},
    )
    api.client.patch(
        "/account/me", headers=owner, json={"profile_visibility": "public"}
    )

    response = api.client.get(f"/users/{owner_id}", headers=viewer)

    body = response.json()
    assert body["details_visible"] is True
    assert body["bio"] == "Mo lai"


def test_identity_stays_visible_when_details_are_hidden(
    api: ApiContext, bearer: Bearer
) -> None:
    """Name and avatar are already public in comments, so they stay in the profile."""
    owner, owner_id = user(api, bearer, "leakident")
    viewer, _ = user(api, bearer, "leakidentview")
    api.client.patch(
        "/account/me", headers=owner, json={"profile_visibility": "private"}
    )

    body = api.client.get(f"/users/{owner_id}", headers=viewer).json()

    assert body["full_name"] == "Test User"
    assert "avatar_url" in body
    assert body["visibility"] == "private"


def test_profile_response_has_no_contact_fields(
    api: ApiContext, bearer: Bearer
) -> None:
    """Phone, address and birth date never belong to the public profile. The
    email key exists since the opt-in, but it stays null until the owner turns
    the setting on."""
    _owner, owner_id = user(api, bearer, "leakcontact")
    viewer, _ = user(api, bearer, "leakcontactview")

    body = api.client.get(f"/users/{owner_id}", headers=viewer).json()

    for field in ("phone", "address", "date_of_birth", "last_login_at"):
        assert field not in body
    assert body["email"] is None


def test_email_is_never_shown_without_the_opt_in(
    api: ApiContext, bearer: Bearer
) -> None:
    # The profile is public and full of details, yet the email stays out until
    # the owner explicitly turns the setting on. The account email is a secret
    # marker: it must not appear anywhere in the response body.
    owner, owner_id = user(api, bearer, "leakemail")
    viewer, _ = user(api, bearer, "leakemailview")
    api.client.patch(
        "/account/me",
        headers=owner,
        json={"bio": "Cong khai", "profile_visibility": "public"},
    )

    response = api.client.get(f"/users/{owner_id}", headers=viewer)

    assert response.status_code == 200
    body = response.json()
    assert body["details_visible"] is True
    assert "leakemail@example.com" not in json.dumps(body)
    assert body["email"] is None


def test_anonymous_viewer_never_receives_the_email(
    api: ApiContext, bearer: Bearer
) -> None:
    # Fully open profile: public visibility plus the email opt-in. The response
    # for a signed-in member carries the address; the same response for a
    # visitor must not, anywhere in the body.
    owner, owner_id = user(api, bearer, "leakanon")
    api.client.patch(
        "/account/me",
        headers=owner,
        json={"profile_visibility": "public", "email_visible": True},
    )

    guest = api.client.get(f"/users/{owner_id}")

    assert guest.status_code == 200
    body = guest.json()
    assert body["details_visible"] is True
    assert body["email"] is None
    assert "@example.com" not in json.dumps(body)
