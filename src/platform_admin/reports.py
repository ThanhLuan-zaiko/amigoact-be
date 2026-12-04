"""Reports people file about organizations, posts, comments, and profiles, and
the platform queue."""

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
from src.models.organizations import Organization
from src.models.platform import ContentReport
from src.pagination import count_rows
from src.platform_admin.access import require_platform_permission
from src.platform_admin.audit import write_audit
from src.platform_admin.report_actions import (
    NONE,
    apply_action,
    check_action,
    required_permission,
)
from src.platform_admin.report_notices import tell_reporters
from src.platform_admin.report_schemas import (
    PlatformReport,
    PlatformReportPage,
    ReportCreated,
    ReportCreateRequest,
    ReportDecision,
)
from src.platform_admin.report_targets import describe_targets, resolve_target
from src.platform_admin.signals import platform_changed

OPEN = "open"
REPORT_LIMIT = 10
REPORT_WINDOW = 3600


def create_report(
    db: Session, reporter: User, payload: ReportCreateRequest
) -> ReportCreated:
    enforce_rate_limit(db, f"report:{reporter.id}", REPORT_LIMIT, REPORT_WINDOW)
    target = resolve_target(db, reporter, payload.target_type, payload.target_id)
    if target.owner_id == reporter.id:
        raise api_error(status.HTTP_409_CONFLICT, "report_own_content")
    report = ContentReport(
        id=uuid.uuid7(),
        reporter_id=reporter.id,
        target_type=payload.target_type,
        target_id=payload.target_id,
        org_id=target.org_id,
        reason=payload.reason,
        details=payload.details,
        status=OPEN,
        target_owner_id=target.owner_id,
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


def owner_violations(db: Session, owner_ids: set[uuid.UUID]) -> dict[uuid.UUID, int]:
    """Contents of each person the platform found in breach. Every report on one
    content closes together, so a content counts once however many reports it had."""
    if not owner_ids:
        return {}
    rows = db.execute(
        select(
            ContentReport.target_owner_id,
            func.count(func.distinct(ContentReport.target_id)),
        )
        .where(
            ContentReport.status == "resolved",
            ContentReport.target_owner_id.in_(owner_ids),
        )
        .group_by(ContentReport.target_owner_id)
    ).all()
    return {owner: count for owner, count in rows if owner is not None}


def report_items(db: Session, rows: Sequence[ContentReport]) -> list[PlatformReport]:
    """Reports with the names of their target, organization, and people."""
    org_ids = {r.org_id for r in rows if r.org_id}
    org_ids |= {r.target_id for r in rows if r.target_type == "organization"}
    orgs = {
        o.id: o
        for o in db.scalars(select(Organization).where(Organization.id.in_(org_ids)))
    }
    targets = describe_targets(db, rows, orgs)
    owner_ids = {r.target_owner_id for r in rows if r.target_owner_id}
    user_ids = {r.reporter_id for r in rows if r.reporter_id}
    user_ids |= {r.handled_by for r in rows if r.handled_by}
    user_ids |= owner_ids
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
    violations = owner_violations(db, owner_ids)
    items = []
    for row in rows:
        org = orgs.get(row.org_id) if row.org_id else None
        target = targets[row.target_id]
        reporter = users.get(row.reporter_id) if row.reporter_id else None
        handler = users.get(row.handled_by) if row.handled_by else None
        owner = users.get(row.target_owner_id) if row.target_owner_id else None
        items.append(
            PlatformReport(
                id=row.id,
                target_type=row.target_type,
                target_id=row.target_id,
                target_label=target.label,
                target_available=target.available,
                context_id=target.context_id,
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
                action=row.action,
                open_on_target=open_counts.get(row.target_id, 0),
                target_owner_id=row.target_owner_id,
                target_owner_name=owner.full_name if owner else None,
                owner_violations=violations.get(row.target_owner_id, 0)
                if row.target_owner_id
                else 0,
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


def _close_reports(
    db: Session,
    report: ContentReport,
    outcome: str,
    note: str | None,
    action: str | None,
    actor: User,
) -> list[uuid.UUID | None]:
    """Close every open report on the report's target; returns their reporters."""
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
            action=action,
            handled_by=actor.id,
            handled_at=datetime.now(UTC),
        )
        .returning(ContentReport.reporter_id)
    )
    return list(result.scalars().all())


def decide(
    db: Session,
    report_id: uuid.UUID,
    outcome: str,
    note: str | None,
    actor: User,
    ip: str | None,
    action: str = NONE,
) -> ReportDecision:
    """Resolve or dismiss a report, together with every other open report on the
    same target: they are about the same content and need one decision.

    Resolving may also act on the content (see report_actions). The reports, the
    action, and the reporters' notifications commit together or not at all.
    """
    report = db.get(ContentReport, report_id, with_for_update=True)
    if report is None:
        raise api_error(status.HTTP_404_NOT_FOUND, "report_not_found")
    if report.status != OPEN:
        raise api_error(status.HTTP_409_CONFLICT, "report_already_handled")
    check_action(action, report.target_type, note)
    if action != NONE:
        # A refusal commits its audit row, so check before anything changes.
        require_platform_permission(db, actor, required_permission(action))
    taken = None if action == NONE else action
    reporters = _close_reports(db, report, outcome, note, taken, actor)
    closed = len(reporters)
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
            "action": taken,
        },
    )
    notified = tell_reporters(db, report, outcome, reporters)
    platform_changed(db, "report", report.id)
    after = apply_action(db, report, action, note or "", actor, ip) if taken else None
    db.commit()
    if after is not None:
        after()
    return ReportDecision(closed=closed, action=taken, notified=notified)
