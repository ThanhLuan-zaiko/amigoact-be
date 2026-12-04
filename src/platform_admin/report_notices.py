"""Telling the people who filed reports what the platform decided.

The notice says only whether the content was found in breach. It never carries
the moderator's note or the action taken: those concern the content's owner.
"""

import uuid
from collections.abc import Iterable
from typing import Any

from sqlalchemy.orm import Session

from src.models.auth import User
from src.models.organizations import Organization
from src.models.platform import ContentReport
from src.models.posts import OrgPost, PostComment
from src.notifications.events import notify
from src.platform_admin.report_targets import excerpt


def target_label(db: Session, report: ContentReport) -> str | None:
    """A short name of the reported content, as the reporter saw it."""
    if report.target_type == "organization":
        org = db.get(Organization, report.target_id)
        return org.name if org else None
    if report.target_type == "post":
        post = db.get(OrgPost, report.target_id)
        return (post.title or excerpt(post.body)) if post else None
    if report.target_type == "comment":
        comment = db.get(PostComment, report.target_id)
        return excerpt(comment.body) if comment else None
    person = db.get(User, report.target_id)
    return person.full_name if person else None


def notice_data(db: Session, report: ContentReport, outcome: str) -> dict[str, Any]:
    org = db.get(Organization, report.org_id) if report.org_id else None
    return {
        "outcome": outcome,
        "target_type": report.target_type,
        "target_label": target_label(db, report),
        "organization_name": org.name if org else None,
        "organization_slug": org.slug if org else None,
    }


def unique_reporters(reporters: Iterable[uuid.UUID | None]) -> list[uuid.UUID]:
    """Each person once, in order, without the reports of deleted accounts."""
    seen: dict[uuid.UUID, None] = {}
    for reporter in reporters:
        if reporter is not None:
            seen.setdefault(reporter, None)
    return list(seen)


def tell_reporters(
    db: Session,
    report: ContentReport,
    outcome: str,
    reporters: Iterable[uuid.UUID | None],
) -> int:
    """One notification per reporter, in the caller's transaction."""
    people = unique_reporters(reporters)
    if not people:
        return 0
    data = notice_data(db, report, outcome)
    for person in people:
        notify(db, person, "report_handled", data)
    return len(people)
