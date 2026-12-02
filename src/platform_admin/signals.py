"""Live signals for the platform team. Call before the commit."""

import uuid

from sqlalchemy.orm import Session

from src.realtime import bus
from src.realtime.names import platform_topic


def platform_changed(db: Session, kind: str, target_id: uuid.UUID | None) -> None:
    """A moderation queue or total changed; open platform pages refetch."""
    bus.emit(
        db,
        platform_topic(),
        {
            "type": "platform.changed",
            "kind": kind,
            "id": str(target_id) if target_id else None,
        },
    )


def revoke_platform_topic(db: Session, user_id: uuid.UUID) -> None:
    """The person lost every platform permission, so their socket stops listening."""
    bus.revoke(db, user_id, [platform_topic()])
