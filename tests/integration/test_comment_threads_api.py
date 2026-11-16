from typing import Any

from tests.activity_helpers import Bearer, user
from tests.conftest import ApiContext
from tests.media_helpers import set_avatar, unique_picture, uploaded
from tests.post_helpers import created, join, open_org

Headers = dict[str, str]


def _comment(
    api: ApiContext, headers: Headers, post_id: str, text: str, **extra: Any
) -> Any:
    return api.client.post(
        f"/posts/{post_id}/comments", headers=headers, json={"body": text, **extra}
    )


def _setup(api: ApiContext, bearer: Bearer) -> tuple[Headers, Headers, str]:
    owner, _ = user(api, bearer, "owner")
    member, _ = user(api, bearer, "member")
    slug = open_org(api, owner)
    join(api, slug, member)
    post = created(api, owner, slug, kind="announcement")
    return owner, member, post["id"]


def test_replies_form_one_level_threads(api: ApiContext, bearer: Bearer) -> None:
    owner, member, post_id = _setup(api, bearer)
    top = _comment(api, owner, post_id, "Ai di cung?").json()
    assert top["parent_id"] is None
    assert top["reply_count"] == 0
    reply = _comment(api, member, post_id, "Minh di", parent_id=top["id"])
    assert reply.status_code == 201
    assert reply.json()["parent_id"] == top["id"]
    # Answering a reply joins the same thread.
    deeper = _comment(api, owner, post_id, "Hen nhe", parent_id=reply.json()["id"])
    assert deeper.json()["parent_id"] == top["id"]

    listed = api.client.get(f"/posts/{post_id}/comments").json()["items"]
    assert [item["id"] for item in listed] == [top["id"]]
    assert listed[0]["reply_count"] == 2
    replies = api.client.get(f"/comments/{top['id']}/replies").json()
    assert [item["body"] for item in replies["items"]] == ["Minh di", "Hen nhe"]
    assert replies["next_after"] is None


def test_likes_count_once_per_person(api: ApiContext, bearer: Bearer) -> None:
    owner, member, post_id = _setup(api, bearer)
    top = _comment(api, owner, post_id, "Chao ca nha").json()
    path = f"/comments/{top['id']}/like"
    assert api.client.put(path, headers=member).status_code == 204
    assert api.client.put(path, headers=member).status_code == 204
    assert api.client.put(path, headers=owner).status_code == 204
    mine = api.client.get(f"/posts/{post_id}/comments", headers=member).json()
    assert mine["items"][0]["like_count"] == 2
    assert mine["items"][0]["liked"] is True
    visitor = api.client.get(f"/posts/{post_id}/comments").json()["items"][0]
    assert visitor["liked"] is False
    assert api.client.delete(path, headers=member).status_code == 204
    assert api.client.delete(path, headers=member).status_code == 204
    after = api.client.get(f"/posts/{post_id}/comments", headers=member).json()
    assert after["items"][0]["like_count"] == 1
    assert after["items"][0]["liked"] is False


def test_comment_shows_the_author_avatar(api: ApiContext, bearer: Bearer) -> None:
    owner, _member, post_id = _setup(api, bearer)
    picture = uploaded(api, owner, unique_picture())
    assert set_avatar(api, owner, picture["id"]).status_code == 204
    body = _comment(api, owner, post_id, "Co anh dai dien").json()
    assert body["author_avatar_url"] == f"/media/{picture['id']}/file"
