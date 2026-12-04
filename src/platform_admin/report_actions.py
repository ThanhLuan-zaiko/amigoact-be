"""What the platform can do to reported content while it resolves a report.

Each action fits one kind of target and needs one platform permission. The
organization and account actions reuse the moderation functions of those pages,
which commit; the post and comment actions only change rows and leave the commit
to the caller. Either way the reports close in the same transaction as the action.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Final

from fastapi import status
from sqlalchemy.orm import Session

from src.auth.errors import api_error
from src.models.auth import User
from src.models.organizations import Organization
from src.models.platform import ContentReport
from src.models.posts import OrgPost, PostComment
from src.platform_admin import service, users
from src.platform_admin.permissions import (
    ORGANIZATIONS_HIDE,
    ORGANIZATIONS_SUSPEND,
    REPORTS_MANAGE,
    USERS_SUSPEND,
)
from src.posts.rules import POST_ACTIVE
from src.posts.signals import POST_HIDDEN, comments_changed, post_changed, post_gone
from src.validation import validation_failure

NONE: Final = "none"
MIN_REASON: Final = 5

# action -> (the target kind it fits, the permission it needs)
ACTIONS: Final[dict[str, tuple[str, str]]] = {
    "hide_organization": ("organization", ORGANIZATIONS_HIDE),
    "suspend_organization": ("organization", ORGANIZATIONS_SUSPEND),
    "hide_post": ("post", REPORTS_MANAGE),
    "delete_comment": ("comment", REPORTS_MANAGE),
    "suspend_user": ("user", USERS_SUSPEND),
}

AfterCommit = Callable[[], None]


def action_problem(action: str, target_type: str, note: str | None) -> dict[str, str]:
    """Field errors of a resolve request, checked before anything changes."""
    if action == NONE:
        return {}
    fit = ACTIONS.get(action)
    if fit is None or fit[0] != target_type:
        return {"action": "report_action_invalid"}
    if note is None:
        return {"note": "missing"}
    if len(note) < MIN_REASON:
        return {"note": "string_too_short"}
    return {}


def check_action(action: str, target_type: str, note: str | None) -> None:
    problem = action_problem(action, target_type, note)
    if problem:
        raise validation_failure(problem)


def required_permission(action: str) -> str:
    return ACTIONS[action][1] if action in ACTIONS else REPORTS_MANAGE


def _gone() -> Exception:
    return api_error(status.HTTP_409_CONFLICT, "report_target_gone")


def _hide_post(
    db: Session, post_id: uuid.UUID, reason: str, actor: User
) -> AfterCommit | None:
    """Hide the post as an organization manager would. Already hidden is fine:
    the content is out of the feed either way."""
    post = db.get(OrgPost, post_id, with_for_update=True)
    if post is None or post.deleted_at is not None or post.status != POST_ACTIVE:
        raise _gone()
    org = db.get(Organization, post.org_id)
    if org is None:
        raise _gone()
    if post.hidden_at is None:
        post_gone(db, post, org, POST_HIDDEN, reason, actor.id)
        post.hidden_at = datetime.now(UTC)
        post.hidden_by = actor.id
        post.pinned_at = None
    org_id = org.id
    return lambda: post_changed(post_id, org_id)


def _delete_comment(db: Session, comment_id: uuid.UUID) -> AfterCommit | None:
    """Soft delete, like a manager: the row keeps its place in the thread."""
    comment = db.get(PostComment, comment_id, with_for_update=True)
    if comment is None:
        raise _gone()
    if comment.deleted_at is None:
        comment.deleted_at = datetime.now(UTC)
    post_id = comment.post_id
    return lambda: comments_changed(post_id)


def apply_action(
    db: Session,
    report: ContentReport,
    action: str,
    reason: str,
    actor: User,
    ip: str | None,
) -> AfterCommit | None:
    """Carry out the action. Commits when the action's own function does; returns
    what to signal once the caller has committed."""
    target_id = report.target_id
    if action in ("hide_organization", "suspend_organization"):
        org = db.get(Organization, target_id)
        if org is None:
            raise _gone()
        if action == "hide_organization":
            service.set_platform_hidden(db, org, True, reason, actor, ip)
        else:
            service.set_suspended(db, org, True, reason, actor, ip)
        return None
    if action == "suspend_user":
        person = db.get(User, target_id)
        if person is None:
            raise _gone()
        users.set_suspended(db, person, True, reason, actor, ip)
        return None
    if action == "hide_post":
        return _hide_post(db, target_id, reason, actor)
    if action == "delete_comment":
        return _delete_comment(db, target_id)
    return None
