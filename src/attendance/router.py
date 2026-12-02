"""Routes for check-in sessions, attendance, appeals, and volunteer hours."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query, status

from src.activities import service as activity_service
from src.attendance import (
    appeals,
    checkin,
    hours,
    org_stats,
    records,
    sessions,
    signals,
    stats,
)
from src.attendance.schemas import (
    ActivityHoursEntry,
    AdjustmentRequest,
    AppealApproveRequest,
    AppealRequest,
    AppealResponse,
    CheckInRequest,
    CheckInResult,
    HourRuleRequest,
    HourRuleResponse,
    ManualRecordRequest,
    MyHours,
    RosterEntry,
    SessionCreateRequest,
    SessionResponse,
)
from src.attendance.stats_rules import MONTH, Bucket
from src.attendance.stats_schemas import MyHourStats, OrgHourStats
from src.auth.deps import Client, CurrentPrincipal, Db
from src.auth.errors import api_error
from src.models.activities import Registration
from src.notifications.delivery import deliver_emails
from src.organizations.access import require_permission
from src.organizations.permissions import (
    ATTENDANCE_APPEALS,
    ATTENDANCE_CHECKIN,
    ATTENDANCE_HOURS,
)
from src.organizations.service import load_organization
from src.validation import IsoDate, Uuid7

router = APIRouter(tags=["attendance"], dependencies=[Depends(deliver_emails)])

Slug = Annotated[str, Path(pattern=r"^[A-Za-z0-9-]{1,80}$")]
AppealStatus = Literal["pending", "approved", "rejected"]


@router.post(
    "/activities/{activity_id}/attendance-sessions",
    status_code=status.HTTP_201_CREATED,
)
def create_session(
    activity_id: Uuid7,
    payload: SessionCreateRequest,
    principal: CurrentPrincipal,
    db: Db,
) -> SessionResponse:
    activity = activity_service.load_activity(db, activity_id, lock=True)
    activity_service.require_activity_manager(
        db, activity, principal.user.id, ATTENDANCE_CHECKIN
    )
    created = sessions.create_session(db, activity, principal.user.id, payload)
    signals.attendance_changed(activity.id)
    return created


@router.get("/activities/{activity_id}/attendance-sessions")
def list_sessions(
    activity_id: Uuid7, principal: CurrentPrincipal, db: Db
) -> list[SessionResponse]:
    activity = activity_service.load_activity(db, activity_id)
    activity_service.require_activity_manager(
        db, activity, principal.user.id, ATTENDANCE_CHECKIN
    )
    return sessions.list_sessions(db, activity.id)


@router.post(
    "/attendance-sessions/{session_id}/close",
    status_code=status.HTTP_204_NO_CONTENT,
)
def close_session(session_id: Uuid7, principal: CurrentPrincipal, db: Db) -> None:
    session = sessions.load_session(db, session_id)
    activity = activity_service.load_activity(
        db, sessions.activity_id_of_session(db, session)
    )
    activity_service.require_activity_manager(
        db, activity, principal.user.id, ATTENDANCE_CHECKIN
    )
    sessions.close_session(db, session)
    signals.attendance_changed(activity.id)


@router.get("/attendance-sessions/{session_id}/roster")
def session_roster(
    session_id: Uuid7, principal: CurrentPrincipal, db: Db
) -> list[RosterEntry]:
    session = sessions.load_session(db, session_id)
    activity = activity_service.load_activity(
        db, sessions.activity_id_of_session(db, session)
    )
    activity_service.require_activity_manager(
        db, activity, principal.user.id, ATTENDANCE_CHECKIN
    )
    return records.session_roster(db, activity.id, session)


@router.post(
    "/attendance-sessions/{session_id}/records",
    status_code=status.HTTP_204_NO_CONTENT,
)
def mark_attended(
    session_id: Uuid7,
    payload: ManualRecordRequest,
    principal: CurrentPrincipal,
    db: Db,
) -> None:
    session = sessions.load_session(db, session_id)
    activity = activity_service.load_activity(
        db, sessions.activity_id_of_session(db, session)
    )
    activity_service.require_activity_manager(
        db, activity, principal.user.id, ATTENDANCE_CHECKIN
    )
    records.mark_attended(
        db, activity, session, payload.registration_id, principal.user.id
    )
    registration = db.get(Registration, payload.registration_id)
    student = registration.student_id if registration else None
    signals.attendance_changed(activity.id, [student])


@router.post(
    "/attendance-records/{record_id}/verify",
    status_code=status.HTTP_204_NO_CONTENT,
)
def verify_record(record_id: Uuid7, principal: CurrentPrincipal, db: Db) -> None:
    record = records.load_record(db, record_id)
    activity = activity_service.load_activity(db, record.activity_id)
    activity_service.require_activity_manager(
        db, activity, principal.user.id, ATTENDANCE_CHECKIN
    )
    student = record.student_id
    records.verify_record(db, activity, record, principal.user.id)
    signals.attendance_changed(activity.id, [student])
    signals.hours_changed(activity.org_id, [student])


@router.delete(
    "/attendance-records/{record_id}", status_code=status.HTTP_204_NO_CONTENT
)
def delete_record(record_id: Uuid7, principal: CurrentPrincipal, db: Db) -> None:
    record = records.load_record(db, record_id)
    activity = activity_service.load_activity(db, record.activity_id)
    activity_service.require_activity_manager(
        db, activity, principal.user.id, ATTENDANCE_CHECKIN
    )
    student = record.student_id  # read before the row is gone
    records.delete_record(db, activity, record)
    signals.attendance_changed(activity.id, [student])
    signals.hours_changed(activity.org_id, [student])


@router.post("/attendance/check-in", status_code=status.HTTP_201_CREATED)
def check_in(
    payload: CheckInRequest,
    principal: CurrentPrincipal,
    db: Db,
    client: Client,
) -> CheckInResult:
    result = checkin.check_in(db, principal.user.id, payload, client)
    signals.attendance_changed(result.activity_id, [principal.user.id])
    return result


@router.post(
    "/registrations/{registration_id}/appeals",
    status_code=status.HTTP_201_CREATED,
    response_model=None,
)
def create_appeal(
    registration_id: Uuid7,
    payload: AppealRequest,
    principal: CurrentPrincipal,
    db: Db,
) -> None:
    registration = db.get(Registration, registration_id)
    if registration is None:
        raise api_error(status.HTTP_404_NOT_FOUND, "registration_not_found")
    activity = activity_service.load_activity(db, registration.activity_id)
    appeals.create_appeal(db, activity, registration, principal.user.id, payload.reason)
    signals.attendance_changed(activity.id, [principal.user.id])


@router.get("/activities/{activity_id}/appeals")
def list_appeals(
    activity_id: Uuid7,
    principal: CurrentPrincipal,
    db: Db,
    appeal_status: Annotated[AppealStatus | None, Query(alias="status")] = None,
) -> list[AppealResponse]:
    activity = activity_service.load_activity(db, activity_id)
    activity_service.require_activity_manager(
        db, activity, principal.user.id, ATTENDANCE_APPEALS
    )
    return appeals.list_appeals(db, activity.id, appeal_status)


@router.post("/appeals/{appeal_id}/approve", status_code=status.HTTP_204_NO_CONTENT)
def approve_appeal(
    appeal_id: Uuid7,
    payload: AppealApproveRequest,
    principal: CurrentPrincipal,
    db: Db,
) -> None:
    appeal = appeals.load_appeal(db, appeal_id)
    activity = activity_service.load_activity(db, appeal.activity_id, lock=True)
    activity_service.require_activity_manager(
        db, activity, principal.user.id, ATTENDANCE_APPEALS
    )
    # Read again under the lock: another reviewer may have resolved it meanwhile.
    appeal = appeals.load_appeal(db, appeal_id)
    student = appeal.student_id
    appeals.approve_appeal(
        db, activity, appeal, principal.user.id, payload.registration_id
    )
    signals.attendance_changed(activity.id, [student])
    signals.hours_changed(activity.org_id, [student])


@router.post("/appeals/{appeal_id}/reject", status_code=status.HTTP_204_NO_CONTENT)
def reject_appeal(appeal_id: Uuid7, principal: CurrentPrincipal, db: Db) -> None:
    appeal = appeals.load_appeal(db, appeal_id)
    activity = activity_service.load_activity(db, appeal.activity_id, lock=True)
    activity_service.require_activity_manager(
        db, activity, principal.user.id, ATTENDANCE_APPEALS
    )
    appeal = appeals.load_appeal(db, appeal_id)
    student = appeal.student_id
    appeals.reject_appeal(db, appeal, principal.user.id)
    signals.attendance_changed(activity.id, [student])


@router.get("/hours/mine")
def my_hours(principal: CurrentPrincipal, db: Db) -> MyHours:
    return hours.my_hours(db, principal.user.id)


@router.get("/hours/mine/stats")
def my_hour_stats(
    principal: CurrentPrincipal,
    db: Db,
    start: Annotated[IsoDate | None, Query(alias="from")] = None,
    end: Annotated[IsoDate | None, Query(alias="to")] = None,
    bucket: Annotated[Bucket, Query()] = MONTH,
    org: Annotated[Uuid7 | None, Query()] = None,
) -> MyHourStats:
    """Totals, a series by week or month, and breakdowns for the dashboard."""
    return stats.my_hour_stats(
        db, principal.user.id, start=start, end=end, bucket=bucket, org_id=org
    )


@router.get("/activities/{activity_id}/hours")
def activity_hours(
    activity_id: Uuid7, principal: CurrentPrincipal, db: Db
) -> list[ActivityHoursEntry]:
    activity = activity_service.load_activity(db, activity_id)
    activity_service.require_activity_manager(
        db, activity, principal.user.id, ATTENDANCE_HOURS
    )
    return hours.activity_hours(db, activity.id)


@router.post(
    "/activities/{activity_id}/hour-adjustments",
    status_code=status.HTTP_204_NO_CONTENT,
)
def adjust_hours(
    activity_id: Uuid7,
    payload: AdjustmentRequest,
    principal: CurrentPrincipal,
    db: Db,
) -> None:
    activity = activity_service.load_activity(db, activity_id, lock=True)
    activity_service.require_activity_manager(
        db, activity, principal.user.id, ATTENDANCE_HOURS
    )
    hours.adjust_hours(db, activity, principal.user.id, payload)
    signals.hours_changed(activity.org_id, [payload.user_id])


@router.get("/organizations/{slug}/hour-rule")
def get_hour_rule(slug: Slug, principal: CurrentPrincipal, db: Db) -> HourRuleResponse:
    org = load_organization(db, slug)
    require_permission(db, org, principal.user.id, ATTENDANCE_HOURS)
    return hours.get_hour_rule(db, org.id)


@router.put("/organizations/{slug}/hour-rule")
def set_hour_rule(
    slug: Slug,
    payload: HourRuleRequest,
    principal: CurrentPrincipal,
    db: Db,
) -> HourRuleResponse:
    org = load_organization(db, slug)
    require_permission(db, org, principal.user.id, ATTENDANCE_HOURS)
    rule = hours.set_hour_rule(db, org.id, payload)
    signals.hours_changed(org.id)
    return rule


@router.get("/organizations/{slug}/hours/stats")
def org_hour_stats(
    slug: Slug,
    principal: CurrentPrincipal,
    db: Db,
    start: Annotated[IsoDate | None, Query(alias="from")] = None,
    end: Annotated[IsoDate | None, Query(alias="to")] = None,
    bucket: Annotated[Bucket, Query()] = MONTH,
) -> OrgHourStats:
    """The organization's hours, by period, activity, and volunteer."""
    org = load_organization(db, slug)
    require_permission(db, org, principal.user.id, ATTENDANCE_HOURS)
    return org_stats.org_hour_stats(db, org.id, start=start, end=end, bucket=bucket)
