"""Regression: post cards in the feed showed initials only, because the organization
reference never carried the logo path. The logo must stay visible in every surface,
including for anonymous visitors reading public posts."""

from pathlib import Path

from tests.activity_helpers import Bearer, user
from tests.conftest import ApiContext
from tests.media_helpers import PNG, uploaded
from tests.post_helpers import created, open_org


def test_public_post_logo_stays_visible_to_anonymous_visitors(
    api: ApiContext, bearer: Bearer, media_root: Path
) -> None:
    owner, _ = user(api, bearer, "reglogo")
    slug = open_org(api, owner)
    logo = uploaded(api, owner, PNG)
    response = api.client.put(
        f"/organizations/{slug}/logo", headers=owner, json={"asset_id": logo["id"]}
    )
    assert response.status_code == 204, response.text
    item = created(api, owner, slug, kind="announcement", title="Anh logo")

    detail = api.client.get(f"/posts/{item['id']}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["org"]["logo_url"] == f"/media/{logo['id']}/file"

    feed = api.client.get("/feed/all")
    assert feed.status_code == 200, feed.text
    row = next(i for i in feed.json()["items"] if i["org"]["slug"] == slug)
    assert row["org"]["logo_url"] == f"/media/{logo['id']}/file"


def test_logo_url_key_is_always_present_in_the_org_reference(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "regnokey")
    slug = open_org(api, owner)
    item = created(api, owner, slug, kind="announcement", title="Kiem tra khoa")

    detail = api.client.get(f"/posts/{item['id']}")

    assert detail.status_code == 200, detail.text
    assert "logo_url" in detail.json()["org"]
