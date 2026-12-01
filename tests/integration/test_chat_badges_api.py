"""Author badges, inbox organization access, and restricted channel membership."""

from typing import Any

from tests.activity_helpers import Bearer, user
from tests.chat_helpers import channel, messages, send, sent
from tests.conftest import ApiContext
from tests.post_helpers import join, open_org
from tests.role_helpers import give, new_role


def _named(api: ApiContext, bearer: Bearer, name: str, full_name: str):
    body = api.register(name, full_name=full_name)
    return bearer(body["tokens"]["access_token"]), body["user"]["id"]


def _org_id(api: ApiContext, headers: dict[str, str], slug: str) -> str:
    value: str = api.client.get(f"/organizations/{slug}", headers=headers).json()["id"]
    return value


def _inbox_orgs(api: ApiContext, headers: dict[str, str]) -> list[dict[str, Any]]:
    response = api.client.get("/chat/inbox", headers=headers)
    assert response.status_code == 200, response.text
    orgs: list[dict[str, Any]] = response.json()["orgs"]
    return orgs


def test_author_badges_follow_ownership_and_the_highest_role(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, owner_id = user(api, bearer, "boss")
    roled, roled_id = user(api, bearer, "roled")
    plain, _ = user(api, bearer, "plain")
    slug = open_org(api, owner)
    join(api, slug, roled)
    join(api, slug, plain)
    org_id = _org_id(api, owner, slug)
    # The first role created ends up higher, because new roles start at the bottom.
    high = new_role(api, slug, owner, "Cao cap", "posts.pin")
    low = new_role(api, slug, owner, "Ho tro", "posts.pin")
    give(api, slug, owner, roled_id, low["id"], high["id"])

    by_owner = sent(api, owner, org_id, "xin chao")
    assert by_owner["author_is_owner"] is True
    assert by_owner["author_role"] is None

    by_roled = sent(api, roled, org_id, "em chao")
    assert by_roled["author_is_owner"] is False
    assert by_roled["author_role"]["name"] == "Cao cap"
    assert by_roled["author_role"]["id"] == high["id"]

    by_plain = sent(api, plain, org_id, "hello")
    assert by_plain["author_is_owner"] is False
    assert by_plain["author_role"] is None

    listed = {row["author_id"]: row for row in messages(api, owner, org_id)}
    assert listed[owner_id]["author_is_owner"] is True
    assert listed[roled_id]["author_role"]["name"] == "Cao cap"

    edited = api.client.patch(
        f"/messages/{by_roled['id']}", headers=roled, json={"body": "sua roi"}
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["author_role"]["name"] == "Cao cap"

    dm = api.client.post(
        f"/organizations/{slug}/chat/dms", headers=owner, json={"user_id": roled_id}
    ).json()
    in_dm = sent(api, roled, dm["room_id"], "tin rieng")
    assert in_dm["author_is_owner"] is False
    assert in_dm["author_role"]["name"] == "Cao cap"


def test_inbox_orgs_carry_ownership_and_channel_creation_with_owned_first(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "own")
    member, member_id = user(api, bearer, "memb")
    first = open_org(api, owner)
    join(api, first, member)
    own = open_org(api, member)

    owner_entries = _inbox_orgs(api, owner)
    assert [entry["viewer_is_owner"] for entry in owner_entries] == [True]
    assert owner_entries[0]["can_create_channels"] is True
    assert owner_entries[0]["slug"] == first

    entries = {entry["slug"]: entry for entry in _inbox_orgs(api, member)}
    assert entries[first]["viewer_is_owner"] is False
    assert entries[first]["can_create_channels"] is False
    assert entries[own]["viewer_is_owner"] is True
    assert entries[own]["can_create_channels"] is True
    ordered = _inbox_orgs(api, member)
    assert ordered[0]["slug"] == own

    role = new_role(api, first, owner, "Tao kenh", "channels.create")
    give(api, first, owner, member_id, role["id"])
    entries = {entry["slug"]: entry for entry in _inbox_orgs(api, member)}
    assert entries[first]["can_create_channels"] is True
    assert entries[first]["viewer_is_owner"] is False


def test_channel_members_listing_follows_the_same_access_as_editing_it(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, owner_id = _named(api, bearer, "boss", "Zed Owner")
    member, member_id = _named(api, bearer, "memb", "An Member")
    outsider, _ = user(api, bearer, "out")
    slug = open_org(api, owner)
    join(api, slug, member)
    join(api, slug, outsider)

    room = channel(
        api, owner, slug, "Noi bo", visibility="restricted", member_ids=[member_id]
    )
    response = api.client.get(f"/chat/channels/{room['id']}/members", headers=owner)
    assert response.status_code == 200, response.text
    items = response.json()["items"]
    # The creator is in their own restricted channel, and rows come by name.
    assert [item["user_id"] for item in items] == [member_id, owner_id]
    assert items[0]["full_name"] == "An Member"
    assert items[0]["added_at"]

    assert (
        api.client.get(
            f"/chat/channels/{room['id']}/members", headers=member
        ).status_code
        == 403
    )
    assert (
        api.client.get(
            f"/chat/channels/{room['id']}/members", headers=outsider
        ).status_code
        == 404
    )

    open_room = channel(api, owner, slug, "Cong khai")
    assert (
        api.client.get(
            f"/chat/channels/{open_room['id']}/members", headers=owner
        ).status_code
        == 409
    )


def test_restricted_creator_without_read_access_still_enters_their_channel(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "boss")
    maker, maker_id = user(api, bearer, "maker")
    slug = open_org(api, owner)
    join(api, slug, maker)
    role = new_role(api, slug, owner, "Tao kenh", "channels.create")
    give(api, slug, owner, maker_id, role["id"])

    room = channel(api, maker, slug, "Kenh moi", visibility="restricted")
    listed = api.client.get(f"/rooms/{room['id']}/messages", headers=maker)
    assert listed.status_code == 200, listed.text
    assert send(api, maker, room["id"], "toi tao kenh nay").status_code == 201

    members = api.client.get(f"/chat/channels/{room['id']}/members", headers=owner)
    assert [item["user_id"] for item in members.json()["items"]] == [maker_id]

    dedup = channel(
        api, owner, slug, "Kenh hai", visibility="restricted", member_ids=[maker_id]
    )
    items = api.client.get(
        f"/chat/channels/{dedup['id']}/members", headers=owner
    ).json()["items"]
    assert len(items) == len({item["user_id"] for item in items})
