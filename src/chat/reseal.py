"""Moving chat text sealed with an old key to the current key.

Only text that an old key opens is rewritten. Text that no key opens, and broken rows, are
left exactly as they are and only counted, so a run never loses a message.
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.chat.crypto import CipherError, KeyMissing, open_with_index, seal
from src.models.chat import OrgRoomMessage


@dataclass
class ResealReport:
    current: int = 0
    resealed: int = 0
    unreadable: list[uuid.UUID] = field(default_factory=list)
    broken: list[uuid.UUID] = field(default_factory=list)


def _reseal_one(
    token: str, bound_to: uuid.UUID, report: ResealReport, row_id: uuid.UUID
) -> str | None:
    """The new token when an old key opened the text, otherwise None."""
    try:
        text, index = open_with_index(token, bound_to)
    except KeyMissing:
        report.unreadable.append(row_id)
        return None
    except CipherError:
        report.broken.append(row_id)
        return None
    if index == 0:
        report.current += 1
        return None
    report.resealed += 1
    return seal(text, bound_to)


def reseal_rows(rows: Iterable[OrgRoomMessage], *, apply: bool) -> ResealReport:
    """Count, and with apply rewrite, the body and the quoted reply text of each row.

    The caller commits. Without apply nothing on the rows changes.
    """
    report = ResealReport()
    for row in rows:
        body = _reseal_one(row.body, row.message_id, report, row.message_id)
        if apply and body is not None:
            row.body = body
        if row.reply_to_body is not None and row.reply_to_id is not None:
            quote = _reseal_one(
                row.reply_to_body, row.reply_to_id, report, row.message_id
            )
            if apply and quote is not None:
                row.reply_to_body = quote
    return report


def reseal_all(db: Session, *, apply: bool) -> ResealReport:
    """Every message, locked while it is rewritten so a concurrent edit cannot be lost."""
    query = select(OrgRoomMessage).order_by(OrgRoomMessage.message_id)
    if apply:
        query = query.with_for_update()
    report = reseal_rows(db.scalars(query), apply=apply)
    if apply:
        db.commit()
    else:
        db.rollback()
    return report
