"""The public profile endpoint through the HTTP layer, with database effects."""

import uuid

from tests.activity_helpers import Bearer, user
from tests.conftest import ApiContext
from tests.post_helpers import comment, created, join, open_org


def _set_profile(api: ApiContext, headers: dict[str, str], **fields: object) -> None:
    response = api.client.patch("/account/me", headers=headers, json=fields)
    assert response.status_code == 200, response.text


def test_profile_shows_details_of_a_public_user(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, owner_id = user(api, bearer, "profpub")
    viewer, _ = user(api, bearer, "profview")
    slug = open_org(api, owner)
    _set_profile(
        api,
        owner,
        bio="Tinh nguyen vien moi truong",
        interests=["so cuu", "chup anh", "So cuu"],
    )

    response = api.client.get(f"/users/{owner_id}", headers=viewer)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["full_name"] == "Test User"
    assert body["visibility"] == "public"
    assert body["is_self"] is False
    assert body["details_visible"] is True
    assert body["bio"] == "Tinh nguyen vien moi truong"
    assert body["interests"] == ["so cuu", "chup anh"]
    assert body["email"] is None
    assert "phone" not in body
    slugs = [org["slug"] for org in body["organizations"]]
    assert slugs == [slug]


def test_profile_marks_the_owner_as_self(api: ApiContext, bearer: Bearer) -> None:
    owner, owner_id = user(api, bearer, "profself")

    response = api.client.get(f"/users/{owner_id}", headers=owner)

    assert response.status_code == 200
    assert response.json()["is_self"] is True


def test_private_profile_hides_details_from_strangers(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, owner_id = user(api, bearer, "profhidden")
    viewer, _ = user(api, bearer, "profstranger")
    open_org(api, owner)
    _set_profile(
        api, owner, bio="Bi mat", interests=["so cuu"], profile_visibility="private"
    )

    response = api.client.get(f"/users/{owner_id}", headers=viewer)

    assert response.status_code == 200
    body = response.json()
    assert body["visibility"] == "private"
    assert body["details_visible"] is False
    assert body["bio"] is None
    assert body["interests"] == []
    assert body["organizations"] == []
    assert body["full_name"] == "Test User"


def test_private_profile_still_opens_for_the_owner(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, owner_id = user(api, bearer, "profselfhidden")
    open_org(api, owner)
    _set_profile(api, owner, bio="Rieng tu", profile_visibility="private")

    response = api.client.get(f"/users/{owner_id}", headers=owner)

    assert response.status_code == 200
    body = response.json()
    assert body["details_visible"] is True
    assert body["bio"] == "Rieng tu"
    assert len(body["organizations"]) == 1


def test_profile_of_a_missing_user_is_a_404(api: ApiContext, bearer: Bearer) -> None:
    viewer, _ = user(api, bearer, "profno404")

    response = api.client.get(f"/users/{uuid.uuid7()}", headers=viewer)

    assert response.status_code == 404
    assert response.json()["detail"] == "user_not_found"


def test_profile_is_unknown_to_a_guest_too(api: ApiContext) -> None:
    response = api.client.get(f"/users/{uuid.uuid7()}")

    assert response.status_code == 404
    assert response.json()["detail"] == "user_not_found"


def test_guest_reads_a_public_profile_without_the_email(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, owner_id = user(api, bearer, "profguest")
    _set_profile(
        api,
        owner,
        bio="Khach xem duoc",
        interests=["so cuu"],
        email_visible=True,
    )

    response = api.client.get(f"/users/{owner_id}")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["details_visible"] is True
    assert body["bio"] == "Khach xem duoc"
    assert body["interests"] == ["so cuu"]
    assert body["is_self"] is False
    # The owner opted in, yet the visitor is anonymous: no email.
    assert body["email"] is None


def test_guest_reads_only_the_identity_of_a_private_profile(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, owner_id = user(api, bearer, "profguestpriv")
    _set_profile(api, owner, bio="Bi mat", profile_visibility="private")

    response = api.client.get(f"/users/{owner_id}")

    assert response.status_code == 200
    body = response.json()
    assert body["details_visible"] is False
    assert body["full_name"] == "Test User"
    assert body["bio"] is None
    assert body["email"] is None


def test_account_update_roundtrips_the_privacy_fields(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "profround")

    _set_profile(
        api,
        owner,
        bio="Gioi thieu",
        interests=["a", "b"],
        profile_visibility="private",
    )
    response = api.client.get("/account/me", headers=owner)

    body = response.json()
    assert body["bio"] == "Gioi thieu"
    assert body["interests"] == ["a", "b"]
    assert body["profile_visibility"] == "private"


def test_comments_carry_the_author_id(api: ApiContext, bearer: Bearer) -> None:
    owner, _ = user(api, bearer, "profcomown")
    member, member_id = user(api, bearer, "profcom")
    slug = open_org(api, owner)
    join(api, slug, member)
    post = created(api, owner, slug, kind="announcement", title="Bai viet")

    response = comment(api, member, post["id"], "Binh luan thu")
    assert response.status_code == 201, response.text

    listing = api.client.get(f"/posts/{post['id']}/comments", headers=member)
    assert listing.status_code == 200
    items = listing.json()["items"]
    assert items[0]["author_id"] == member_id


def test_profile_shows_email_only_when_the_owner_opted_in(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, owner_id = user(api, bearer, "profemail")
    viewer, _ = user(api, bearer, "profemailview")

    hidden = api.client.get(f"/users/{owner_id}", headers=viewer)
    assert hidden.status_code == 200
    assert hidden.json()["email"] is None

    _set_profile(api, owner, email_visible=True)
    account = api.client.get("/account/me", headers=owner).json()
    shown = api.client.get(f"/users/{owner_id}", headers=viewer)
    assert shown.status_code == 200
    assert shown.json()["email"] == account["email"]


def test_profile_hides_email_of_a_private_user_even_when_opted_in(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, owner_id = user(api, bearer, "profprivemail")
    viewer, _ = user(api, bearer, "profprivemailview")
    _set_profile(api, owner, email_visible=True, profile_visibility="private")

    response = api.client.get(f"/users/{owner_id}", headers=viewer)

    assert response.status_code == 200
    body = response.json()
    assert body["details_visible"] is False
    assert body["email"] is None


def test_account_response_carries_the_email_visibility_setting(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "profacc")

    before = api.client.get("/account/me", headers=owner)
    assert before.status_code == 200
    assert before.json()["email_visible"] is False

    _set_profile(api, owner, email_visible=True)
    after = api.client.get("/account/me", headers=owner)
    assert after.json()["email_visible"] is True
