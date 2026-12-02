"""Posts, comments, attendance, hours, and organization profile update live
(rollout phases 3 and 4)."""

from tests.activity_helpers import Bearer, make_org, published, sign_up, user
from tests.attendance_helpers import check_in, open_session
from tests.conftest import ApiContext
from tests.post_helpers import join, open_org, post
from tests.realtime_helpers import (
    event_types,
    frames_until_pong,
    org_id_of,
    realtime_ticket,
    subscribe,
)


def test_a_comment_reaches_everyone_reading_the_post(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "owner")
    reader, _ = user(api, bearer, "reader")
    slug = open_org(api, owner)
    join(api, slug, reader)
    listing = f"org:{org_id_of(api, slug, owner)}"

    with api.client.websocket_connect(
        f"/ws?ticket={realtime_ticket(api, reader)}"
    ) as ws:
        assert subscribe(ws, listing)["op"] == "subscribed"
        created = post(api, owner, slug)
        assert created.status_code == 201, created.text
        page = f"post:{created.json()['id']}"
        posted = frames_until_pong(ws)
        assert subscribe(ws, page)["op"] == "subscribed"
        commented = api.client.post(
            f"/posts/{created.json()['id']}/comments",
            headers=owner,
            json={"body": "Chao moi nguoi"},
        )
        frames = frames_until_pong(ws)

    assert commented.status_code == 201, commented.text
    assert event_types(posted, listing) == ["posts.changed"]
    assert event_types(frames, page) == ["comments.changed"]


def test_check_in_updates_the_activity_and_the_volunteer(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "owner")
    volunteer, volunteer_id = user(api, bearer, "volunteer")
    activity = published(api, owner, make_org(api, owner))
    sign_up(api, volunteer, activity["id"])
    page = f"activity:{activity['id']}"

    with api.client.websocket_connect(
        f"/ws?ticket={realtime_ticket(api, owner)}"
    ) as manager:
        assert subscribe(manager, page)["op"] == "subscribed"
        session = open_session(api, owner, activity["id"])
        opened = frames_until_pong(manager)
        with api.client.websocket_connect(
            f"/ws?ticket={realtime_ticket(api, volunteer)}"
        ) as own:
            checked = check_in(api, volunteer, token=session["qr_token"])
            heard = frames_until_pong(manager)
            mine = frames_until_pong(own)

    assert checked.status_code == 201, checked.text
    assert event_types(opened, page) == ["attendance.changed"]
    assert event_types(heard, page) == ["attendance.changed"]
    assert event_types(mine, f"user:{volunteer_id}") == ["registrations.changed"]


def test_hour_rule_tells_the_managers(api: ApiContext, bearer: Bearer) -> None:
    owner, _ = user(api, bearer, "owner")
    slug = make_org(api, owner)
    review = f"org-managers:{org_id_of(api, slug, owner)}"

    with api.client.websocket_connect(
        f"/ws?ticket={realtime_ticket(api, owner)}"
    ) as ws:
        assert subscribe(ws, review)["op"] == "subscribed"
        saved = api.client.put(
            f"/organizations/{slug}/hour-rule",
            headers=owner,
            json={"multiplier": "1.5"},
        )
        frames = frames_until_pong(ws)

    assert saved.status_code == 200, saved.text
    assert event_types(frames, review) == ["hours.changed"]


def test_profile_edits_reach_members(api: ApiContext, bearer: Bearer) -> None:
    owner, _ = user(api, bearer, "owner")
    member, _ = user(api, bearer, "member")
    slug = open_org(api, owner)
    join(api, slug, member)
    members = f"org:{org_id_of(api, slug, owner)}"

    with api.client.websocket_connect(
        f"/ws?ticket={realtime_ticket(api, member)}"
    ) as ws:
        assert subscribe(ws, members)["op"] == "subscribed"
        edited = api.client.patch(
            f"/organizations/{slug}",
            headers=owner,
            json={"description": "Gioi thieu moi cua cau lac bo"},
        )
        frames = frames_until_pong(ws)

    assert edited.status_code == 200, edited.text
    assert event_types(frames, members) == ["organization.changed"]


def test_deleting_tells_members_and_the_owner(api: ApiContext, bearer: Bearer) -> None:
    owner, owner_id = user(api, bearer, "owner")
    slug = make_org(api, owner)
    members = f"org:{org_id_of(api, slug, owner)}"

    with api.client.websocket_connect(
        f"/ws?ticket={realtime_ticket(api, owner)}"
    ) as ws:
        assert subscribe(ws, members)["op"] == "subscribed"
        deleted = api.client.delete(f"/organizations/{slug}", headers=owner)
        frames = frames_until_pong(ws)

    assert deleted.status_code == 204, deleted.text
    assert event_types(frames, members) == ["organization.changed"]
    assert event_types(frames, f"user:{owner_id}") == ["organizations.changed"]
