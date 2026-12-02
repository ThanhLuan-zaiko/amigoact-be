"""Live events of certificates and their templates.

The certificate services commit on their own, so these run after the commit
with bus.publish. Events are signals only: pages fetch through the API.
"""

import uuid

from src.realtime import bus
from src.realtime.names import activity_topic, managers_topic, user_topic


def certificates_changed(
    org_id: uuid.UUID,
    activity_id: uuid.UUID | None = None,
    recipient: uuid.UUID | None = None,
) -> None:
    """Certificates were issued, revoked, or reinstated, or a template changed.

    Managers' certificate pages reload, the activity page refreshes its
    certificate state, and the recipient's own certificate list reloads.
    """
    body = {"type": "certificates.changed", "org_id": str(org_id)}
    bus.publish(managers_topic(org_id), body)
    if activity_id is not None:
        bus.publish(activity_topic(activity_id), body)
    if recipient is not None:
        bus.publish(user_topic(recipient), body)
