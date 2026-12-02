"""Platform routes beyond organization moderation: exports, accounts, reports,
system health, and quick search.

Included before the main platform router, so /platform/organizations/export is
matched before /platform/organizations/{org_id}.
"""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import Response

from src.auth.deps import Client, CurrentPrincipal, Db
from src.platform_admin import exports, reports, system, users
from src.platform_admin.access import require_platform_permission
from src.platform_admin.params import (
    AuditFilterParams,
    Direction,
    Limit,
    Offset,
    OrgFilterParams,
    Search,
)
from src.platform_admin.permissions import (
    AUDIT_READ,
    ORGANIZATIONS_READ,
    REPORTS_MANAGE,
    REPORTS_READ,
    SYSTEM_READ,
    USERS_READ,
    USERS_SUSPEND,
)
from src.platform_admin.report_schemas import (
    PlatformReportPage,
    ReportCreated,
    ReportCreateRequest,
    ReportDecision,
    ReportDecisionRequest,
)
from src.platform_admin.schemas import NoteRequest, ReasonRequest
from src.platform_admin.system_schemas import SearchResult, SystemHealth
from src.platform_admin.user_schemas import PlatformUserDetail, PlatformUserPage
from src.validation import Uuid7

router = APIRouter(prefix="/platform", tags=["platform"])
reports_router = APIRouter(tags=["reports"])

CSV = "text/csv; charset=utf-8"


def _csv(body: str, name: str) -> Response:
    return Response(
        content=body,
        media_type=CSV,
        headers={"Content-Disposition": f'attachment; filename="{name}.csv"'},
    )


@router.get("/organizations/export")
def export_organizations(
    principal: CurrentPrincipal, db: Db, client: Client, filters: OrgFilterParams
) -> Response:
    require_platform_permission(db, principal.user, ORGANIZATIONS_READ)
    body = exports.organizations_csv(db, filters, principal.user, client.ip)
    return _csv(body, "organizations")


@router.get("/audit-logs/export")
def export_audit_logs(
    principal: CurrentPrincipal,
    db: Db,
    client: Client,
    filters: Annotated[AuditFilterParams, Depends()],
) -> Response:
    require_platform_permission(db, principal.user, AUDIT_READ)
    body = exports.audit_csv(db, filters, principal.user, client.ip)
    return _csv(body, "audit-logs")


@router.get("/users")
def list_users(
    principal: CurrentPrincipal,
    db: Db,
    q: Search = None,
    state: Literal["all", "active", "suspended", "deleted"] = "all",
    sort: Literal["created_at", "name", "last_login_at"] = "created_at",
    dir: Direction = "desc",
    limit: Limit = 20,
    offset: Offset = 0,
) -> PlatformUserPage:
    require_platform_permission(db, principal.user, USERS_READ)
    return users.list_users(
        db,
        search=q,
        state=state,
        sort=sort,
        direction=dir,
        limit=limit,
        offset=offset,
    )


@router.get("/users/{user_id}")
def read_user(
    user_id: Uuid7, principal: CurrentPrincipal, db: Db
) -> PlatformUserDetail:
    require_platform_permission(db, principal.user, USERS_READ)
    return users.detail(db, users.load_user(db, user_id))


@router.post("/users/{user_id}/suspend")
def suspend_user(
    user_id: Uuid7,
    payload: ReasonRequest,
    principal: CurrentPrincipal,
    db: Db,
    client: Client,
) -> PlatformUserDetail:
    require_platform_permission(db, principal.user, USERS_SUSPEND)
    target = users.load_user(db, user_id)
    return users.set_suspended(
        db, target, True, payload.reason, principal.user, client.ip
    )


@router.post("/users/{user_id}/unsuspend")
def unsuspend_user(
    user_id: Uuid7,
    payload: NoteRequest,
    principal: CurrentPrincipal,
    db: Db,
    client: Client,
) -> PlatformUserDetail:
    require_platform_permission(db, principal.user, USERS_SUSPEND)
    target = users.load_user(db, user_id)
    return users.set_suspended(
        db, target, False, payload.note, principal.user, client.ip
    )


@router.get("/reports")
def list_reports(
    principal: CurrentPrincipal,
    db: Db,
    state: Literal["all", "open", "resolved", "dismissed"] = "open",
    target_type: Literal["all", "organization", "post", "comment", "user"] = "all",
    org_id: Uuid7 | None = None,
    limit: Limit = 20,
    offset: Offset = 0,
) -> PlatformReportPage:
    require_platform_permission(db, principal.user, REPORTS_READ)
    return reports.list_reports(
        db,
        state=state,
        target_type=target_type,
        org_id=org_id,
        limit=limit,
        offset=offset,
    )


@router.post("/reports/{report_id}/resolve")
def resolve_report(
    report_id: Uuid7,
    payload: ReportDecisionRequest,
    principal: CurrentPrincipal,
    db: Db,
    client: Client,
) -> ReportDecision:
    require_platform_permission(db, principal.user, REPORTS_MANAGE)
    return reports.decide(
        db, report_id, "resolved", payload.note, principal.user, client.ip
    )


@router.post("/reports/{report_id}/dismiss")
def dismiss_report(
    report_id: Uuid7,
    payload: ReportDecisionRequest,
    principal: CurrentPrincipal,
    db: Db,
    client: Client,
) -> ReportDecision:
    require_platform_permission(db, principal.user, REPORTS_MANAGE)
    return reports.decide(
        db, report_id, "dismissed", payload.note, principal.user, client.ip
    )


@router.get("/system")
def read_system(principal: CurrentPrincipal, db: Db) -> SystemHealth:
    require_platform_permission(db, principal.user, SYSTEM_READ)
    return system.health(db)


@router.get("/search")
def quick_search(
    principal: CurrentPrincipal,
    db: Db,
    q: Annotated[
        str, Query(min_length=1, max_length=100, pattern=r"^[^\x00-\x1f\x7f]*$")
    ],
) -> SearchResult:
    access = require_platform_permission(db, principal.user, ORGANIZATIONS_READ)
    return system.search(db, q.strip(), include_users=access.has(USERS_READ))


@reports_router.post("/reports", status_code=status.HTTP_201_CREATED)
def file_report(
    payload: ReportCreateRequest, principal: CurrentPrincipal, db: Db
) -> ReportCreated:
    return reports.create_report(db, principal.user, payload)
