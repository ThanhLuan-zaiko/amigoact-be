"""The post organization reference carries the logo path for cards in the feed."""

from pathlib import Path

from tests.activity_helpers import Bearer, user
from tests.conftest import ApiContext
from tests.media_helpers import PNG, uploaded
from tests.post_helpers import created, open_org


def _attach_logo(api: ApiContext, headers: dict[str, str], slug: str) -> dict:
    logo = uploaded(api, headers, PNG)
    response = api.client.put(
        f"/organizations/{slug}/logo", headers=headers, json={"asset_id": logo["id"]}
    )
    assert response.status_code == 204, response.text
    return logo


def test_post_response_carries_the_org_logo_path(
    api: ApiContext, bearer: Bearer, media_root: Path
) -> None:
    owner, _ = user(api, bearer, "logoown")
    slug = open_org(api, owner)
    logo = _attach_logo(api, owner, slug)

    body = created(api, owner, slug, kind="announcement", title="Co logo")

    assert body["org"]["logo_url"] == f"/media/{logo['id']}/file"


def test_post_response_has_a_null_logo_without_one(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "nologoown")
    slug = open_org(api, owner)

    body = created(api, owner, slug, kind="announcement", title="Khong logo")

    assert body["org"]["logo_url"] is None


def test_home_feed_and_org_list_expose_the_logo(
    api: ApiContext, bearer: Bearer, media_root: Path
) -> None:
    owner, _ = user(api, bearer, "feedlogo")
    slug = open_org(api, owner)
    logo = _attach_logo(api, owner, slug)
    created(api, owner, slug, kind="announcement", title="Feed logo")

    feed = api.client.get("/feed/all", headers=owner)
    assert feed.status_code == 200, feed.text
    row = next(item for item in feed.json()["items"] if item["org"]["slug"] == slug)
    assert row["org"]["logo_url"] == f"/media/{logo['id']}/file"

    listing = api.client.get(f"/organizations/{slug}/posts")
    assert listing.status_code == 200, listing.text
    assert listing.json()["items"][0]["org"]["logo_url"] == (
        f"/media/{logo['id']}/file"
    )
