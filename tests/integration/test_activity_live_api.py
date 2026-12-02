"""Activity pages, lists, and registrations update live (rollout phase 2)."""

from tests.activity_helpers import Bearer, add_shift, make_org, published, sign_up, user
from tests.conftest import ApiContext
from tests.post_helpers import join, open_org
from tests.realtime_helpers import (
    event_types,
    frames_until_pong,
    org_id_of,
    realtime_ticket,
    subscribe,
)


def test_signing_up_updates_the_page_the_list_and_my_registrations(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "owner")
    volunteer, volunteer_id = user(api, bearer, "volunteer")
    slug = make_org(api, owner)
    org = org_id_of(api, slug, owner)
    activity = published(api, owner, slug)
    page, listing = f"activity:{activity['id']}", f"org:{org}"

    with api.client.websocket_connect(
        f"/ws?ticket={realtime_ticket(api, owner)}"
    ) as manager:
        assert subscribe(manager, page)["op"] == "subscribed"
        assert subscribe(manager, listing)["op"] == "subscribed"
        with api.client.websocket_connect(
            f"/ws?ticket={realtime_ticket(api, volunteer)}"
        ) as own:
            sign_up(api, volunteer, activity["id"])
            heard = frames_until_pong(manager)
            mine = frames_until_pong(own)

    assert event_types(heard, page) == ["activity.changed"]
    assert event_types(heard, listing) == ["activities.changed"]
    assert event_types(mine, f"user:{volunteer_id}") == ["registrations.changed"]
    changed = next(f for f in heard if f.get("topic") == page)
    assert changed["activity_id"] == activity["id"]
    assert changed["org_id"] == org


def test_review_tells_the_registrant(api: ApiContext, bearer: Bearer) -> None:
    owner, _ = user(api, bearer, "owner")
    volunteer, volunteer_id = user(api, bearer, "volunteer")
    slug = make_org(api, owner)
    activity = published(api, owner, slug, requires_approval=True)
    registration = sign_up(api, volunteer, activity["id"])

    with api.client.websocket_connect(
        f"/ws?ticket={realtime_ticket(api, volunteer)}"
    ) as own:
        assert subscribe(own, f"activity:{activity['id']}")["op"] == "subscribed"
        reviewed = api.client.post(
            f"/registrations/{registration['id']}/approve", headers=owner, json={}
        )
        frames = frames_until_pong(own)

    assert reviewed.status_code == 204, reviewed.text
    assert event_types(frames, f"activity:{activity['id']}") == ["activity.changed"]
    assert "registrations.changed" in event_types(frames, f"user:{volunteer_id}")


def test_shift_and_status_changes_reach_open_pages(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "owner")
    member, _ = user(api, bearer, "member")
    slug = make_org(api, owner)
    activity = published(api, owner, slug)
    page = f"activity:{activity['id']}"

    with api.client.websocket_connect(
        f"/ws?ticket={realtime_ticket(api, member)}"
    ) as ws:
        assert subscribe(ws, page)["op"] == "subscribed"
        add_shift(api, owner, activity["id"])
        shifted = frames_until_pong(ws)
        api.client.post(f"/activities/{activity['id']}/cancel", headers=owner)
        cancelled = frames_until_pong(ws)

    assert event_types(shifted, page) == ["activity.changed"]
    assert event_types(cancelled, page) == ["activity.changed"]


def test_members_hear_a_new_activity_on_the_org_topic(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "owner")
    member, _ = user(api, bearer, "member")
    slug = open_org(api, owner)
    join(api, slug, member)
    listing = f"org:{org_id_of(api, slug, owner)}"

    with api.client.websocket_connect(
        f"/ws?ticket={realtime_ticket(api, member)}"
    ) as ws:
        assert subscribe(ws, listing)["op"] == "subscribed"
        published(api, owner, slug)
        frames = frames_until_pong(ws)

    # Creating the draft and publishing it each send one signal.
    assert event_types(frames, listing) == ["activities.changed", "activities.changed"]
