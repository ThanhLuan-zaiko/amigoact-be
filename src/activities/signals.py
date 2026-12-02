"""Live events of activities, shifts, and registrations.

The activity services commit on their own, so these run after the commit with
bus.publish. Events are signals only: pages fetch through the API, which checks
access again, so a draft's id never goes out on the organization topic.
"""

import uuid
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.models.activities import Registration
from src.realtime import bus
from src.realtime.names import activity_topic, org_topic, user_topic


def activity_changed(
    activity_id: uuid.UUID,
    org_id: uuid.UUID,
    registrants: Iterable[uuid.UUID] = (),
) -> None:
    """Seats, shifts, status, or details changed.

    Open activity pages, the organization's activity lists, and the "my
    registrations" page of each registrant reload.
    """
    bus.publish(
        activity_topic(activity_id),
        {
            "type": "activity.changed",
            "activity_id": str(activity_id),
            "org_id": str(org_id),
        },
    )
    bus.publish(
        org_topic(org_id), {"type": "activities.changed", "org_id": str(org_id)}
    )
    for user_id in sorted(set(registrants)):
        bus.publish(
            user_topic(user_id),
            {"type": "registrations.changed", "activity_id": str(activity_id)},
        )


def registrant_of(db: Session, registration_id: uuid.UUID) -> uuid.UUID | None:
    """The volunteer a registration belongs to, read before a review changes it."""
    return db.scalar(
        select(Registration.student_id).where(
            Registration.registration_id == registration_id
        )
    )
