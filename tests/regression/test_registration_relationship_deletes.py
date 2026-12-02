"""Deleting a parent leaves its registrations to the database cascade.

Without passive_deletes="all", the ORM would try to set activity_id or student_id to
NULL on loaded registrations, which the NOT NULL columns refuse.
"""

import uuid

from sqlalchemy.orm import Session

from src.app import app
from src.models.activities import Activity, Registration
from src.models.auth import User
from tests.activity_helpers import Bearer, make_org, published, sign_up, user
from tests.conftest import ApiContext


def test_deleting_an_activity_with_loaded_registrations_cascades(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "owner")
    volunteer, _ = user(api, bearer, "volunteer")
    activity = published(api, owner, make_org(api, owner))
    registration_id = uuid.UUID(sign_up(api, volunteer, activity["id"])["id"])

    with Session(app.state.engine) as db:
        row = db.get(Activity, uuid.UUID(activity["id"]))
        assert row is not None
        assert len(row.registrations) == 1  # loaded on purpose
        db.delete(row)
        db.commit()

    with Session(app.state.engine) as db:
        assert db.get(Registration, registration_id) is None


def test_deleting_a_volunteer_with_loaded_registrations_cascades(
    api: ApiContext, bearer: Bearer
) -> None:
    owner, _ = user(api, bearer, "owner")
    volunteer, volunteer_id = user(api, bearer, "volunteer")
    activity = published(api, owner, make_org(api, owner))
    registration_id = uuid.UUID(sign_up(api, volunteer, activity["id"])["id"])

    with Session(app.state.engine) as db:
        person = db.get(User, uuid.UUID(volunteer_id))
        assert person is not None
        assert len(person.activities) == 1  # loaded on purpose
        db.delete(person)
        db.commit()

    with Session(app.state.engine) as db:
        assert db.get(Registration, registration_id) is None
