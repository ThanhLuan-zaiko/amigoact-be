"""Live signals for the platform team. Call before the commit."""

import uuid

from sqlalchemy.orm import Session

from src.realtime import bus
from src.realtime.names import platform_topic, user_topic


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


def suspended_event(reason: str | None) -> dict[str, str | None]:
    """What the locked account hears: the page shows the reason, then signs out."""
    return {"type": "account.suspended", "reason": reason}


def account_suspended(db: Session, user_id: uuid.UUID, reason: str | None) -> None:
    """Tell the account it was locked. Call before revoking its topics, so this
    event reaches the socket while it still hears its own topic."""
    bus.emit(db, user_topic(user_id), suspended_event(reason))


def platform_revoked(db: Session, user_id: uuid.UUID, reason: str) -> None:
    """The person lost every platform role; an open platform page shows why, then leaves."""
    bus.emit(db, user_topic(user_id), {"type": "platform.revoked", "reason": reason})
