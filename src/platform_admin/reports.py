"""Reports people file about organizations and posts, and the platform queue."""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

from fastapi import status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from src.auth.errors import api_error
from src.auth.rate_limit import enforce_rate_limit
from src.models.auth import User
from src.models.organizations import Organization, OrganizationMember
from src.models.platform import ContentReport
from src.models.posts import OrgPost
from src.pagination import count_rows
from src.platform_admin.audit import write_audit
from src.platform_admin.report_schemas import (
    PlatformReport,
    PlatformReportPage,
    ReportCreated,
    ReportCreateRequest,
    ReportDecision,
)
from src.platform_admin.signals import platform_changed

OPEN = "open"
REPORT_LIMIT = 10
REPORT_WINDOW = 3600


def _live_org(db: Session, org_id: uuid.UUID) -> Organization | None:
    org = db.get(Organization, org_id)
    if org is None or org.deleted_at is not None or org.status != "active":
        return None
    return org


def _is_member(db: Session, org_id: uuid.UUID, user_id: uuid.UUID) -> bool:
    member = db.get(OrganizationMember, (org_id, user_id))
    return member is not None and member.status == "active"


def _resolve_target(
    db: Session, reporter: User, target_type: str, target_id: uuid.UUID
) -> tuple[uuid.UUID, uuid.UUID]:
    """The organization a report belongs to and the target's author or owner.

    A target the reporter cannot see answers the same as a missing one."""
    missing = api_error(status.HTTP_404_NOT_FOUND, "report_target_not_found")
    if target_type == "organization":
        org = _live_org(db, target_id)
        if org is None:
            raise missing
        return org.id, org.owner_id
    post = db.get(OrgPost, target_id)
    if (
        post is None
        or post.deleted_at is not None
        or post.hidden_at is not None
        or post.status != "active"
    ):
        raise missing
    org = _live_org(db, post.org_id)
    if org is None:
        raise missing
    if post.visibility != "public" and not _is_member(db, org.id, reporter.id):
        raise missing
    return org.id, post.author_id


def create_report(
    db: Session, reporter: User, payload: ReportCreateRequest
) -> ReportCreated:
    enforce_rate_limit(db, f"report:{reporter.id}", REPORT_LIMIT, REPORT_WINDOW)
    org_id, owner_id = _resolve_target(
        db, reporter, payload.target_type, payload.target_id
    )
    if owner_id == reporter.id:
        raise api_error(status.HTTP_409_CONFLICT, "report_own_content")
    report = ContentReport(
        id=uuid.uuid7(),
        reporter_id=reporter.id,
        target_type=payload.target_type,
        target_id=payload.target_id,
        org_id=org_id,
        reason=payload.reason,
        details=payload.details,
        status=OPEN,
    )
    db.add(report)
    # Flush before the live signal: emitting runs a query, which would flush
    # outside this guard.
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        if "content_reports_open_uq" in str(exc.orig):
            raise api_error(status.HTTP_409_CONFLICT, "report_already_open") from exc
        raise
    platform_changed(db, "report", report.id)
    db.commit()
    return ReportCreated(id=report.id, status=OPEN)


def report_items(db: Session, rows: Sequence[ContentReport]) -> list[PlatformReport]:
    """Reports with the names of their target, organization, and people."""
    org_ids = {r.org_id for r in rows if r.org_id}
    post_ids = {r.target_id for r in rows if r.target_type == "post"}
    orgs = {
        o.id: o
        for o in db.scalars(select(Organization).where(Organization.id.in_(org_ids)))
    }
    posts = {
        p.post_id: p
        for p in db.scalars(select(OrgPost).where(OrgPost.post_id.in_(post_ids)))
    }
    user_ids = {r.reporter_id for r in rows if r.reporter_id}
    user_ids |= {r.handled_by for r in rows if r.handled_by}
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(user_ids)))}
    open_counts = dict(
        db.execute(
            select(ContentReport.target_id, func.count())
            .where(
                ContentReport.status == OPEN,
                ContentReport.target_id.in_({r.target_id for r in rows}),
            )
            .group_by(ContentReport.target_id)
        ).all()
    )
    items = []
    for row in rows:
        org = orgs.get(row.org_id) if row.org_id else None
        if row.target_type == "post":
            post = posts.get(row.target_id)
            label = (post.title or (post.body or "")[:80]) if post else None
            available = bool(post and post.deleted_at is None)
        else:
            label = org.name if org else None
            available = bool(org and org.deleted_at is None)
        reporter = users.get(row.reporter_id) if row.reporter_id else None
        handler = users.get(row.handled_by) if row.handled_by else None
        items.append(
            PlatformReport(
                id=row.id,
                target_type=row.target_type,
                target_id=row.target_id,
                target_label=label,
                target_available=available,
                org_id=row.org_id,
                organization_name=org.name if org else None,
                organization_slug=org.slug if org else None,
                reason=row.reason,
                details=row.details,
                status=row.status,
                reporter_id=row.reporter_id,
                reporter_name=reporter.full_name if reporter else None,
                created_at=row.created_at,
                handled_by_name=handler.full_name if handler else None,
                handled_at=row.handled_at,
                resolution_note=row.resolution_note,
                open_on_target=open_counts.get(row.target_id, 0),
            )
        )
    return items


def list_reports(
    db: Session,
    *,
    state: str,
    target_type: str,
    org_id: uuid.UUID | None,
    limit: int,
    offset: int,
) -> PlatformReportPage:
    query = select(ContentReport)
    if state != "all":
        query = query.where(ContentReport.status == state)
    if target_type != "all":
        query = query.where(ContentReport.target_type == target_type)
    if org_id:
        query = query.where(ContentReport.org_id == org_id)
    # The open queue is worked oldest first; handled reports read newest first.
    order = (
        ContentReport.created_at.asc()
        if state == OPEN
        else ContentReport.created_at.desc()
    )
    query = query.order_by(order, ContentReport.id)
    rows = db.scalars(query.limit(limit + 1).offset(offset)).all()
    return PlatformReportPage(
        items=report_items(db, rows[:limit]),
        next_offset=offset + limit if len(rows) > limit else None,
        total=count_rows(db, query),
    )


def decide(
    db: Session,
    report_id: uuid.UUID,
    outcome: str,
    note: str | None,
    actor: User,
    ip: str | None,
) -> ReportDecision:
    """Resolve or dismiss a report, together with every other open report on the
    same target: they are about the same content and need one decision."""
    report = db.get(ContentReport, report_id)
    if report is None:
        raise api_error(status.HTTP_404_NOT_FOUND, "report_not_found")
    if report.status != OPEN:
        raise api_error(status.HTTP_409_CONFLICT, "report_already_handled")
    result = db.execute(
        update(ContentReport)
        .where(
            ContentReport.target_type == report.target_type,
            ContentReport.target_id == report.target_id,
            ContentReport.status == OPEN,
        )
        .values(
            status=outcome,
            resolution_note=note,
            handled_by=actor.id,
            handled_at=datetime.now(UTC),
        )
    )
    closed = int(getattr(result, "rowcount", 0) or 0)
    write_audit(
        db,
        actor_id=actor.id,
        action=f"platform.report.{'resolve' if outcome == 'resolved' else 'dismiss'}",
        org_id=report.org_id,
        resource_type="report",
        resource_id=report.id,
        ip=ip,
        metadata={
            "target_type": report.target_type,
            "report_reason": report.reason,
            "note": note,
            "closed": closed,
        },
    )
    platform_changed(db, "report", report.id)
    db.commit()
    return ReportDecision(closed=closed)
