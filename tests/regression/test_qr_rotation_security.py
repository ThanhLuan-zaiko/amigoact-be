"""A photo of the check-in QR stops working once the screen has moved on.

Regression guard: the QR used to show one token for the whole session, so a
picture of it could be sent to someone absent, who was then counted present.
"""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.app import app
from src.attendance.qr_rotation import GRACE_STEPS, STEP_SECONDS, issue, parse
from src.models.attendance import QrCode, QrScanLog
from tests.activity_helpers import Bearer, make_org, published, sign_up, user
from tests.attendance_helpers import check_in, open_session
from tests.conftest import ApiContext


def secret_of(session_id: str) -> str:
    with Session(app.state.engine) as db:
        secret = db.scalar(
            select(QrCode.code).where(QrCode.session_id == uuid.UUID(session_id))
        )
    assert secret is not None
    return secret


def test_an_old_photo_of_the_qr_is_refused(api: ApiContext, bearer: Bearer) -> None:
    owner, _ = user(api, bearer, "owner")
    volunteer, _ = user(api, bearer, "volunteer")
    activity = published(api, owner, make_org(api, owner))
    sign_up(api, volunteer, activity["id"])
    session = open_session(api, owner, activity["id"])
    taken = datetime.now(UTC) - timedelta(seconds=STEP_SECONDS * (GRACE_STEPS + 2))
    photo, _ = issue(secret_of(session["id"]), uuid.UUID(session["id"]), taken)

    response = check_in(api, volunteer, token=photo)

    assert response.status_code == 409
    assert response.json()["detail"] == "checkin_qr_expired"
    with Session(app.state.engine) as db:
        logged = db.scalar(select(QrScanLog.result).where(QrScanLog.qr_code == photo))
    assert logged == "expired"
    # The token on screen right now still works.
    assert check_in(api, volunteer, token=session["qr_token"]).status_code == 201


def test_the_secret_never_reaches_the_screen(api: ApiContext, bearer: Bearer) -> None:
    owner, _ = user(api, bearer, "owner")
    activity = published(api, owner, make_org(api, owner))
    session = open_session(api, owner, activity["id"])
    secret = secret_of(session["id"])

    listed = api.client.get(
        f"/activities/{activity['id']}/attendance-sessions", headers=owner
    ).text

    assert secret not in listed
    assert secret not in session["qr_token"]
    parsed = parse(session["qr_token"])
    assert parsed is not None and str(parsed.session_id) == session["id"]
