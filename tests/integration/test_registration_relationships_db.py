"""The volunteer-activity relationships read the rows the API wrote."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from src.app import app
from src.models.activities import Activity, Registration
from src.models.auth import User
from tests.activity_helpers import (
    Bearer,
    add_shift,
    make_org,
    published,
    sign_up,
    user,
)
from tests.conftest import ApiContext


def test_relationships_follow_registrations_both_ways(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "owner")
    volunteer, volunteer_id = user(api, bearer, "volunteer")
    other, other_id = user(api, bearer, "other")
    slug = make_org(api, owner)
    first = published(api, owner, slug)
    second = published(api, owner, slug, title=f"Hoat dong hai {api.tag}")
    sign_up(api, volunteer, first["id"])
    sign_up(api, volunteer, second["id"])
    sign_up(api, other, first["id"])

    with Session(app.state.engine) as db:
        person = db.scalars(
            select(User)
            .where(User.id == uuid.UUID(volunteer_id))
            .options(
                selectinload(User.registrations).selectinload(Registration.activity)
            )
        ).one()
        activity = db.get(Activity, uuid.UUID(first["id"]))
        assert activity is not None

        assert {str(a.id) for a in person.activities} == {first["id"], second["id"]}
        assert {str(p.id) for p in activity.participants} == {volunteer_id, other_id}
        assert activity.organization.slug == slug


def test_shift_registration_reaches_its_slot(api: ApiContext, bearer: Bearer) -> None:
    owner, _ = user(api, bearer, "owner")
    volunteer, _ = user(api, bearer, "volunteer")
    activity = published(api, owner, make_org(api, owner))
    shift = add_shift(api, owner, activity["id"])
    registration = sign_up(api, volunteer, activity["id"], shift_id=shift["id"])

    with Session(app.state.engine) as db:
        row = db.get(Registration, uuid.UUID(registration["id"]))
        assert row is not None
        assert row.slot is not None and str(row.slot.slot_id) == shift["id"]
        assert row.student.email == api.email("volunteer")
