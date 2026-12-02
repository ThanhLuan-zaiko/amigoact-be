"""What a report points at: organizations, posts, comments, and profiles.

Resolving checks the reporter can see the target; describing gives the queue a
label, whether the target still exists, and the post a comment belongs to.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from fastapi import status
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.auth.errors import api_error
from src.models.auth import User
from src.models.organizations import Organization, OrganizationMember
from src.models.platform import ContentReport
from src.models.posts import OrgPost, PostComment

LABEL_LENGTH = 80


@dataclass(frozen=True)
class Target:
    org_id: uuid.UUID | None
    # The author or owner, who may not report their own content.
    owner_id: uuid.UUID


@dataclass(frozen=True)
class TargetInfo:
    label: str | None
    available: bool
    # The post a comment sits under, so the queue can link to it.
    context_id: uuid.UUID | None = None


def _live_org(db: Session, org_id: uuid.UUID) -> Organization | None:
    org = db.get(Organization, org_id)
    if org is None or org.deleted_at is not None or org.status != "active":
        return None
    return org


def _is_member(db: Session, org_id: uuid.UUID, user_id: uuid.UUID) -> bool:
    member = db.get(OrganizationMember, (org_id, user_id))
    return member is not None and member.status == "active"


def _visible_post(db: Session, post_id: uuid.UUID, reporter: User) -> OrgPost | None:
    post = db.get(OrgPost, post_id)
    if (
        post is None
        or post.deleted_at is not None
        or post.hidden_at is not None
        or post.status != "active"
    ):
        return None
    if _live_org(db, post.org_id) is None:
        return None
    if post.visibility != "public" and not _is_member(db, post.org_id, reporter.id):
        return None
    return post


def resolve_target(
    db: Session, reporter: User, target_type: str, target_id: uuid.UUID
) -> Target:
    """A target the reporter cannot see answers the same as a missing one."""
    missing = api_error(status.HTTP_404_NOT_FOUND, "report_target_not_found")
    if target_type == "organization":
        org = _live_org(db, target_id)
        if org is None:
            raise missing
        return Target(org.id, org.owner_id)
    if target_type == "post":
        post = _visible_post(db, target_id, reporter)
        if post is None:
            raise missing
        return Target(post.org_id, post.author_id)
    if target_type == "comment":
        comment = db.get(PostComment, target_id)
        if comment is None or comment.deleted_at is not None:
            raise missing
        post = _visible_post(db, comment.post_id, reporter)
        if post is None:
            raise missing
        return Target(post.org_id, comment.author_id)
    person = db.get(User, target_id)
    if (
        person is None
        or person.status != "active"
        or (person.profile_visibility != "public" and person.id != reporter.id)
    ):
        raise missing
    return Target(None, person.id)


def excerpt(text: str | None) -> str | None:
    if not text:
        return None
    flat = " ".join(text.split())
    return flat if len(flat) <= LABEL_LENGTH else f"{flat[: LABEL_LENGTH - 3]}..."


def describe_targets(
    db: Session, rows: Sequence[ContentReport], orgs: dict[uuid.UUID, Organization]
) -> dict[uuid.UUID, TargetInfo]:
    """Label and availability of every target in a page of reports."""

    def ids(kind: str) -> set[uuid.UUID]:
        return {row.target_id for row in rows if row.target_type == kind}

    posts = {
        p.post_id: p
        for p in db.scalars(select(OrgPost).where(OrgPost.post_id.in_(ids("post"))))
    }
    comments = {
        c.comment_id: c
        for c in db.scalars(
            select(PostComment).where(PostComment.comment_id.in_(ids("comment")))
        )
    }
    people = {u.id: u for u in db.scalars(select(User).where(User.id.in_(ids("user"))))}
    info: dict[uuid.UUID, TargetInfo] = {}
    for row in rows:
        if row.target_type == "post":
            post = posts.get(row.target_id)
            info[row.target_id] = TargetInfo(
                (post.title or excerpt(post.body)) if post else None,
                bool(post and post.deleted_at is None),
            )
        elif row.target_type == "comment":
            comment = comments.get(row.target_id)
            info[row.target_id] = TargetInfo(
                excerpt(comment.body) if comment else None,
                bool(comment and comment.deleted_at is None),
                comment.post_id if comment else None,
            )
        elif row.target_type == "user":
            person = people.get(row.target_id)
            info[row.target_id] = TargetInfo(
                person.full_name if person else None,
                bool(person and person.status != "deleted"),
            )
        else:
            org = orgs.get(row.target_id)
            info[row.target_id] = TargetInfo(
                org.name if org else None, bool(org and org.deleted_at is None)
            )
    return info
