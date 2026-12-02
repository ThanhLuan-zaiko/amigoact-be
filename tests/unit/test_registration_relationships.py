"""The volunteer-activity many-to-many, checked on the mapping alone (no database)."""

from sqlalchemy import inspect
from sqlalchemy.orm import configure_mappers

from src.models.activities import Activity, ActivitySlot, Registration
from src.models.auth import User
from src.models.base import Base


def test_registration_is_the_association_object_between_users_and_activities() -> None:
    configure_mappers()
    student = inspect(Registration).relationships["student"]
    activity = inspect(Registration).relationships["activity"]

    assert student.mapper.class_ is User
    assert activity.mapper.class_ is Activity
    assert student.back_populates == "registrations"
    assert activity.back_populates == "registrations"
    # reviewed_by also points at users; the student side must use student_id only.
    assert [column.name for column in student.local_columns] == ["student_id"]


def test_collections_leave_deletes_to_the_database() -> None:
    configure_mappers()
    owners: list[type[Base]] = [User, Activity]
    for owner in owners:
        collection = inspect(owner).relationships["registrations"]
        assert collection.mapper.class_ is Registration
        assert collection.passive_deletes == "all"


def test_both_sides_stay_in_step_in_memory() -> None:
    volunteer = User(full_name="Tinh nguyen vien", email="v@example.com")
    cleanup = Activity(title="Don rac")
    planting = Activity(title="Trong cay")
    shift = ActivitySlot(title="Ca sang")

    first = Registration(student=volunteer, activity=cleanup, slot=shift)
    Registration(student=volunteer, activity=planting)

    assert volunteer.activities == [cleanup, planting]
    assert cleanup.participants == [volunteer]
    assert planting.participants == [volunteer]
    assert first in volunteer.registrations and first in cleanup.registrations
    assert first.slot is shift
