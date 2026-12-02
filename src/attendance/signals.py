"""Live events of attendance, appeals, and hours.

The attendance services commit on their own, so these run after the commit
with bus.publish. Events are signals only: pages fetch through the API.
"""

import uuid
from collections.abc import Iterable

from src.realtime import bus
from src.realtime.names import activity_topic, managers_topic, user_topic


def _tell(people: Iterable[uuid.UUID | None], body: dict[str, str]) -> None:
    for user_id in sorted({person for person in people if person is not None}):
        bus.publish(user_topic(user_id), body)


def attendance_changed(
    activity_id: uuid.UUID, people: Iterable[uuid.UUID | None] = ()
) -> None:
    """A session opened or closed, someone checked in, or an appeal moved.

    The activity's attendance views reload, and so does each volunteer's own
    registration list, where their attendance and appeal state shows.
    """
    body = {"type": "attendance.changed", "activity_id": str(activity_id)}
    bus.publish(activity_topic(activity_id), body)
    _tell(people, {"type": "registrations.changed", "activity_id": str(activity_id)})


def hours_changed(org_id: uuid.UUID, people: Iterable[uuid.UUID | None] = ()) -> None:
    """Hours or the hour rule changed: managers' statistics and each person's hours."""
    body = {"type": "hours.changed", "org_id": str(org_id)}
    bus.publish(managers_topic(org_id), body)
    _tell(people, body)
