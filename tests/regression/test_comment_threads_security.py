from typing import Any

from tests.activity_helpers import Bearer, user
from tests.conftest import ApiContext
from tests.post_helpers import created, join, open_org


def _comment(
    api: ApiContext, headers: dict[str, str], post_id: str, **extra: Any
) -> Any:
    return api.client.post(
        f"/posts/{post_id}/comments", headers=headers, json={"body": "Hi", **extra}
    )


def test_reply_cannot_point_at_another_post_or_a_deleted_comment(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "owner")
    slug = open_org(api, owner)
    first = created(api, owner, slug, kind="announcement")["id"]
    second = created(api, owner, slug, kind="announcement")["id"]
    elsewhere = _comment(api, owner, second).json()
    wrong = _comment(api, owner, first, parent_id=elsewhere["id"])
    assert wrong.status_code == 422
    assert wrong.json()["detail"][0]["type"] == "comment_parent_invalid"
    gone = _comment(api, owner, first).json()
    api.client.delete(f"/comments/{gone['id']}", headers=owner)
    late = _comment(api, owner, first, parent_id=gone["id"])
    assert late.status_code == 422


def test_likes_need_an_account_and_a_live_comment(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "owner")
    stranger, _ = user(api, bearer, "stranger")
    slug = open_org(api, owner)
    post_id = created(api, owner, slug, kind="announcement")["id"]
    top = _comment(api, owner, post_id).json()
    path = f"/comments/{top['id']}/like"
    assert api.client.put(path).status_code == 401
    # Reading a public post is enough to like; commenting still needs membership.
    assert api.client.put(path, headers=stranger).status_code == 204
    api.client.delete(f"/comments/{top['id']}", headers=owner)
    assert api.client.put(path, headers=stranger).status_code == 404


def test_member_post_comments_stay_hidden_from_outsiders(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "owner")
    member, _ = user(api, bearer, "member")
    outsider, _ = user(api, bearer, "outsider")
    slug = open_org(api, owner)
    join(api, slug, member)
    talk = created(api, member, slug, title="Noi bo", body="Chi thanh vien")
    top = _comment(api, member, talk["id"]).json()
    assert api.client.get(f"/comments/{top['id']}/replies").status_code == 404
    like = api.client.put(f"/comments/{top['id']}/like", headers=outsider)
    assert like.status_code == 404
