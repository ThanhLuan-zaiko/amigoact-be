from tests.activity_helpers import Bearer, make_org, published, user
from tests.conftest import ApiContext


def test_title_search_and_city_filter_keep_working(
    api: ApiContext, bearer: Bearer
) -> None:
    # The search box now also matches the city. Title search and the older
    # ?city= filter, which old links still carry, must keep their meaning.
    owner, _ = user(api, bearer, "owner")
    slug = make_org(api, owner)
    activity = published(api, owner, slug, city="Ha Noi")
    by_title = api.client.get("/activities", params={"q": api.tag})
    assert [item["id"] for item in by_title.json()["items"]] == [activity["id"]]
    narrowed = api.client.get("/activities", params={"q": api.tag, "city": "Hue"})
    assert narrowed.json()["items"] == []


def test_wildcards_in_the_search_are_plain_text(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "owner")
    published(api, owner, make_org(api, owner))
    found = api.client.get("/activities", params={"q": f"{api.tag}%_"})
    assert found.status_code == 200
    assert found.json()["items"] == []
