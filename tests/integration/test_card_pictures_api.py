from typing import Any

from tests.activity_helpers import Bearer, make_org, published, user
from tests.conftest import ApiContext
from tests.media_helpers import unique_picture, uploaded
from tests.post_helpers import created

Headers = dict[str, str]


def _picture(api: ApiContext, headers: Headers) -> dict[str, Any]:
    return uploaded(api, headers, unique_picture())


def _activity_item(api: ApiContext, activity_id: str) -> dict[str, Any]:
    items = api.client.get("/activities", params={"q": api.tag}).json()["items"]
    return next(item for item in items if item["id"] == activity_id)


def _org_item(api: ApiContext, slug: str) -> dict[str, Any]:
    response = api.client.get("/organizations", params={"q": api.tag})
    assert response.status_code == 200
    return next(item for item in response.json()["items"] if item["slug"] == slug)


def test_activity_card_shows_the_picture_of_a_post_about_it(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "owner")
    slug = make_org(api, owner)
    activity = published(api, owner, slug)
    first, second = _picture(api, owner), _picture(api, owner)
    created(
        api,
        owner,
        slug,
        kind="announcement",
        activity_id=activity["id"],
        media_ids=[first["id"], second["id"]],
    )
    picture = _activity_item(api, activity["id"])["picture"]
    assert picture == {"url": first["url"], "focus": first["focus"]}
    org_list = f"/organizations/{slug}/activities"
    listed = api.client.get(org_list).json()["items"][0]
    assert listed["picture"]["url"] == first["url"]


def test_activity_card_falls_back_to_the_organization_cover(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "owner")
    slug = make_org(api, owner)
    activity = published(api, owner, slug)
    assert _activity_item(api, activity["id"])["picture"] is None
    cover = _picture(api, owner)
    response = api.client.patch(
        f"/organizations/{slug}", headers=owner, json={"cover_asset_id": cover["id"]}
    )
    assert response.status_code == 200, response.text
    picture = _activity_item(api, activity["id"])["picture"]
    assert picture["url"] == cover["url"]


def test_directory_shows_pictures_of_the_newest_public_posts(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "owner")
    slug = make_org(api, owner)
    assert _org_item(api, slug)["post_pictures"] == []
    older = [_picture(api, owner) for _ in range(3)]
    created(api, owner, slug, kind="announcement", media_ids=[p["id"] for p in older])
    newer = [_picture(api, owner) for _ in range(2)]
    created(api, owner, slug, kind="announcement", media_ids=[p["id"] for p in newer])
    urls = [p["url"] for p in _org_item(api, slug)["post_pictures"]]
    assert urls == [newer[0]["url"], newer[1]["url"], older[0]["url"], older[1]["url"]]


def test_post_carries_the_picture_of_its_activity(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "owner")
    slug = make_org(api, owner)
    activity = published(api, owner, slug)
    photo = _picture(api, owner)
    post = created(
        api,
        owner,
        slug,
        kind="announcement",
        activity_id=activity["id"],
        media_ids=[photo["id"]],
    )
    response = api.client.get(f"/posts/{post['id']}")
    assert response.status_code == 200
    linked = response.json()["activity"]
    assert linked["id"] == activity["id"]
    assert linked["picture"] == {"url": photo["url"], "focus": photo["focus"]}
