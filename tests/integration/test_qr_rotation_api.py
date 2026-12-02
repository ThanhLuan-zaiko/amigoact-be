"""The session API hands out the rotating QR token and when to fetch the next one."""

from datetime import datetime

from src.attendance.qr_rotation import STEP_SECONDS
from tests.activity_helpers import Bearer, make_org, published, user
from tests.conftest import ApiContext


def test_open_session_shows_a_token_and_its_rotation_time(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "owner")
    activity = published(api, owner, make_org(api, owner))
    created = api.client.post(
        f"/activities/{activity['id']}/attendance-sessions", headers=owner, json={}
    )
    assert created.status_code == 201, created.text
    body = created.json()

    rotates = datetime.fromisoformat(body["qr_rotates_at"])
    assert body["qr_token"].count(".") == 2
    assert int(rotates.timestamp()) % STEP_SECONDS == 0

    closed = api.client.post(f"/attendance-sessions/{body['id']}/close", headers=owner)
    assert closed.status_code in (200, 204), closed.text
    listed = api.client.get(
        f"/activities/{activity['id']}/attendance-sessions", headers=owner
    ).json()

    assert listed[0]["qr_token"] is None
    assert listed[0]["qr_rotates_at"] is None
