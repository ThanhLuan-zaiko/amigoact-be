"""Reviews and awards that wait for a lock must act on what the other side committed.

Each test holds a lock in one session and makes the real change there, without
committing. The second operation runs in a background thread, the same steps as its
route, and must wait. After the holder commits, it must see the committed change.
"""

import uuid
from collections.abc import Callable
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from src.activities import registrations
from src.activities.service import load_activity
from src.app import app
from src.attendance import appeals
from src.attendance.hours import award_for_completion
from src.models.activities import Registration
from src.models.attendance import AttendanceAppeal, VolunteerHourLedger
from tests.activity_helpers import Bearer, make_org, published, sign_up, user
from tests.attendance_helpers import check_in, complete, open_session, start_now
from tests.conftest import ApiContext
from tests.regression.test_race_conditions import Background

REASON = "Toi co mat nhung quen quet ma"


def approve_work(registration_id: uuid.UUID, actor: uuid.UUID) -> Callable[..., None]:
    """The steps of POST /registrations/{id}/approve, without the permission check."""

    def work(db: Session) -> None:
        activity_id = registrations.activity_id_of(db, registration_id)
        load_activity(db, activity_id, lock=True)
        registrations.approve_registration(db, registration_id, actor, None)

    return work


def test_approve_waits_for_a_cancel_and_is_refused_once_it_commits(
    api: ApiContext, bearer: Bearer
) -> None:
    # Guard: the approve must decide on the registration as it is after the lock.
    # A copy cached before the lock would turn a cancelled registration into approved.
    owner, owner_id = user(api, bearer, "owner")
    volunteer, _ = user(api, bearer, "volunteer")
    activity = published(api, owner, make_org(api, owner), requires_approval=True)
    registration_id = uuid.UUID(sign_up(api, volunteer, activity["id"])["id"])

    with Session(app.state.engine) as holder:
        # A cancel in progress: it has locked the activity and changed the status.
        load_activity(holder, uuid.UUID(activity["id"]), lock=True)
        holder.execute(
            update(Registration)
            .where(Registration.registration_id == registration_id)
            .values(status="cancelled")
        )
        approve = Background(approve_work(registration_id, uuid.UUID(owner_id)))
        assert approve.still_waiting()
        holder.commit()
    approve.finish()

    assert isinstance(approve.error, HTTPException)
    assert approve.error.detail == "registration_not_pending"
    with Session(app.state.engine) as db:
        row = db.get(Registration, registration_id)
        assert row is not None and row.status == "cancelled"


def reject_appeal_work(appeal_id: uuid.UUID, actor: uuid.UUID) -> Callable[..., None]:
    """The steps of POST /appeals/{id}/reject, without the permission check."""

    def work(db: Session) -> None:
        appeal = appeals.load_appeal(db, appeal_id)
        load_activity(db, appeal.activity_id, lock=True)
        appeals.reject_appeal(db, appeals.load_appeal(db, appeal_id), actor)

    return work


def test_appeal_reject_waits_for_an_approve(api: ApiContext, bearer: Bearer) -> None:
    # Regression guard: a reject did not lock at all, so it could undo an approve.
    owner, owner_id = user(api, bearer, "owner")
    volunteer, _ = user(api, bearer, "volunteer")
    activity = published(api, owner, make_org(api, owner), hours_awarded="3")
    registration = sign_up(api, volunteer, activity["id"])
    complete(api, owner, activity["id"])
    created = api.client.post(
        f"/registrations/{registration['id']}/appeals",
        headers=volunteer,
        json={"reason": REASON},
    )
    assert created.status_code == 201, created.text
    with Session(app.state.engine) as db:
        appeal_id = db.scalars(
            select(AttendanceAppeal.appeal_id).where(
                AttendanceAppeal.activity_id == uuid.UUID(activity["id"])
            )
        ).one()

    with Session(app.state.engine) as holder:
        # An approve in progress: it has locked the activity and resolved the appeal.
        load_activity(holder, uuid.UUID(activity["id"]), lock=True)
        holder.execute(
            update(AttendanceAppeal)
            .where(AttendanceAppeal.appeal_id == appeal_id)
            .values(status="approved")
        )
        reject = Background(reject_appeal_work(appeal_id, uuid.UUID(owner_id)))
        assert reject.still_waiting()
        holder.commit()
    reject.finish()

    assert isinstance(reject.error, HTTPException)
    assert reject.error.detail == "appeal_not_pending"


def attended_but_open(
    api: ApiContext, owner: dict[str, str], volunteer: dict[str, str], slug: str
) -> uuid.UUID:
    """An activity the volunteer checked in to, started, and not yet completed."""
    activity = published(api, owner, slug, hours_awarded="4.5")
    sign_up(api, volunteer, activity["id"])
    session = open_session(api, owner, activity["id"])
    assert check_in(api, volunteer, token=session["qr_token"]).status_code == 201
    start_now(activity["id"])
    return uuid.UUID(activity["id"])


def award_work(activity_id: uuid.UUID, actor: uuid.UUID) -> Callable[..., None]:
    def work(db: Session) -> None:
        award_for_completion(db, load_activity(db, activity_id, lock=True), actor)
        db.commit()

    return work


def test_two_awards_in_one_term_keep_the_cap(api: ApiContext, bearer: Bearer) -> None:
    # Regression guard: two activities ending together both read the same term total,
    # so together they could award more than the organization's cap.
    owner, owner_id = user(api, bearer, "owner")
    volunteer, volunteer_id = user(api, bearer, "volunteer")
    slug = make_org(api, owner)
    rule = api.client.put(
        f"/organizations/{slug}/hour-rule",
        headers=owner,
        json={"multiplier": "1", "cap_hours": "6"},
    )
    assert rule.status_code == 200, rule.text
    first = attended_but_open(api, owner, volunteer, slug)
    second = attended_but_open(api, owner, volunteer, slug)
    actor = uuid.UUID(owner_id)

    with Session(app.state.engine) as holder:
        award_for_completion(holder, load_activity(holder, first, lock=True), actor)
        award = Background(award_work(second, actor))
        assert award.still_waiting()
        holder.commit()
    award.finish()

    assert award.error is None
    with Session(app.state.engine) as db:
        total = db.scalar(
            select(func.sum(VolunteerHourLedger.hours)).where(
                VolunteerHourLedger.student_id == uuid.UUID(volunteer_id)
            )
        )
    assert total == Decimal("6.00")
