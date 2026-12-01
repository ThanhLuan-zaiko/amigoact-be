"""Behavior later changes must not break: restricted membership and the top role badge."""

from tests.activity_helpers import Bearer, user
from tests.chat_helpers import channel, sent
from tests.conftest import ApiContext
from tests.post_helpers import join, open_org
from tests.role_helpers import give, new_role


def test_restricted_creator_is_never_locked_out_of_the_channel_they_made(
    api: ApiContext, bearer: Bearer
) -> None:
    """A creator holding channels.create but not channels.read_restricted still sees it."""
    owner, _ = user(api, bearer, "boss")
    maker, maker_id = user(api, bearer, "maker")
    slug = open_org(api, owner)
    join(api, slug, maker)
    role = new_role(api, slug, owner, "Tao kenh", "channels.create")
    give(api, slug, owner, maker_id, role["id"])

    room = channel(api, maker, slug, "Kenh kin", visibility="restricted")
    response = api.client.get(f"/rooms/{room['id']}/messages", headers=maker)
    assert response.status_code == 200, response.text


def test_author_role_is_the_highest_role_not_an_arbitrary_one(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "boss")
    member, member_id = user(api, bearer, "member")
    slug = open_org(api, owner)
    join(api, slug, member)
    org_id = api.client.get(f"/organizations/{slug}", headers=owner).json()["id"]
    # New roles enter at the bottom, so the first one created outranks the second.
    high = new_role(api, slug, owner, "Vai cao", "posts.pin")
    low = new_role(api, slug, owner, "Vai thap", "posts.pin")
    # Handed out in reverse order on purpose: the order of role_ids must not matter.
    give(api, slug, owner, member_id, low["id"], high["id"])

    message = sent(api, member, org_id, "hello")
    assert message["author_role"]["name"] == "Vai cao"
