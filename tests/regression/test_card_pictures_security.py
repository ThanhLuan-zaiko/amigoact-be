from tests.activity_helpers import Bearer, make_org, published, user
from tests.conftest import ApiContext
from tests.media_helpers import unique_picture, uploaded
from tests.post_helpers import created


def _directory_urls(api: ApiContext, slug: str) -> list[str]:
    items = api.client.get("/organizations", params={"q": api.tag}).json()["items"]
    item = next(entry for entry in items if entry["slug"] == slug)
    return [picture["url"] for picture in item["post_pictures"]]


def test_hidden_and_draft_post_pictures_stay_off_cards(
    api: ApiContext, bearer: Bearer
) -> None:
    # Cards are public. A picture from a post a visitor may not read must not leak
    # through them. Member posts cannot carry media (members_post_has_no_media),
    # so hidden posts and drafts are the cases left.
    owner, _ = user(api, bearer, "owner")
    slug = make_org(api, owner)
    activity = published(api, owner, slug)
    hidden_picture = uploaded(api, owner, unique_picture())
    hidden = created(
        api,
        owner,
        slug,
        kind="announcement",
        activity_id=activity["id"],
        media_ids=[hidden_picture["id"]],
    )
    hide = api.client.post(
        f"/posts/{hidden['id']}/hide",
        headers=owner,
        json={"reason": "Ly do kiem duyet"},
    )
    assert hide.status_code == 204
    draft_picture = uploaded(api, owner, unique_picture())
    created(
        api,
        owner,
        slug,
        kind="announcement",
        draft=True,
        media_ids=[draft_picture["id"]],
    )
    assert _directory_urls(api, slug) == []
    items = api.client.get("/activities", params={"q": api.tag}).json()["items"]
    assert [item["picture"] for item in items] == [None]


def test_deleted_post_pictures_leave_the_cards(api: ApiContext, bearer: Bearer) -> None:
    owner, _ = user(api, bearer, "owner")
    slug = make_org(api, owner)
    picture = uploaded(api, owner, unique_picture())
    post = created(api, owner, slug, kind="announcement", media_ids=[picture["id"]])
    assert _directory_urls(api, slug) == [picture["url"]]
    response = api.client.delete(f"/posts/{post['id']}", headers=owner)
    assert response.status_code in (200, 204)
    assert _directory_urls(api, slug) == []


def test_post_activity_falls_back_to_the_cover_without_a_public_picture(
    api: ApiContext, bearer: Bearer
) -> None:
    # A text-only post about an activity must not borrow a picture it cannot show;
    # the organization cover stands in, as on the activity list.
    owner, _ = user(api, bearer, "owner")
    slug = make_org(api, owner)
    activity = published(api, owner, slug)
    post = created(api, owner, slug, kind="announcement", activity_id=activity["id"])
    linked = api.client.get(f"/posts/{post['id']}").json()["activity"]
    assert linked["picture"] is None
    cover = uploaded(api, owner, unique_picture())
    api.client.patch(
        f"/organizations/{slug}", headers=owner, json={"cover_asset_id": cover["id"]}
    )
    linked = api.client.get(f"/posts/{post['id']}").json()["activity"]
    assert linked["picture"]["url"] == cover["url"]
