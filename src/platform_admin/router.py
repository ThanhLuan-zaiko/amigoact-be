"""Routes of the platform administration center."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, status

from src.auth.deps import Client, CurrentPrincipal, Db
from src.notifications.delivery import deliver_emails
from src.platform_admin import admins, queries, service
from src.platform_admin.access import get_platform_access, require_platform_permission
from src.platform_admin.audit import audit_summary, list_audit_logs
from src.platform_admin.permissions import (
    ADMINS_MANAGE,
    ADMINS_READ,
    AUDIT_READ,
    ORGANIZATIONS_HIDE,
    ORGANIZATIONS_READ,
    ORGANIZATIONS_SUSPEND,
    ORGANIZATIONS_VERIFY,
)
from src.platform_admin.schemas import (
    AdminGrantRequest,
    AdminRoleRequest,
    AuditLogPage,
    AuditLogSummary,
    NoteRequest,
    PlatformAccessResponse,
    PlatformAdminResponse,
    PlatformOrganizationDetail,
    PlatformOrganizationPage,
    PlatformStats,
    ReasonRequest,
    VerificationUpdateRequest,
)
from src.validation import Uuid7

router = APIRouter(
    prefix="/platform",
    tags=["platform"],
    dependencies=[Depends(deliver_emails)],
)

Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=100_000)]
Search = Annotated[str | None, Query(max_length=100, pattern=r"^[^\x00-\x1f\x7f]*$")]


@router.get("/access")
def read_access(principal: CurrentPrincipal, db: Db) -> PlatformAccessResponse:
    access = get_platform_access(db, principal.user)
    return PlatformAccessResponse(
        permissions=sorted(access.permissions),
        roles=list(access.roles),
        bootstrap=access.bootstrap,
    )


@router.get("/stats")
def read_stats(principal: CurrentPrincipal, db: Db) -> PlatformStats:
    require_platform_permission(db, principal.user, ORGANIZATIONS_READ)
    return queries.stats(db)


@router.get("/organizations")
def list_platform_organizations(
    principal: CurrentPrincipal,
    db: Db,
    q: Search = None,
    state: Literal["all", "active", "suspended", "deleted"] = "all",
    legal_status: Literal["all", "none", "pending", "verified"] = "all",
    visibility: Literal["all", "public", "hidden", "unlisted"] = "all",
    limit: Limit = 20,
    offset: Offset = 0,
) -> PlatformOrganizationPage:
    require_platform_permission(db, principal.user, ORGANIZATIONS_READ)
    return queries.list_organizations(
        db,
        search=q,
        state=state,
        legal_status=legal_status,
        visibility=visibility,
        limit=limit,
        offset=offset,
    )


@router.get("/organizations/{org_id}")
def read_platform_organization(
    org_id: Uuid7, principal: CurrentPrincipal, db: Db
) -> PlatformOrganizationDetail:
    require_platform_permission(db, principal.user, ORGANIZATIONS_READ)
    return service.detail(db, service.load_organization(db, org_id))


@router.patch("/organizations/{org_id}/verification")
def update_verification(
    org_id: Uuid7,
    payload: VerificationUpdateRequest,
    principal: CurrentPrincipal,
    db: Db,
    client: Client,
) -> PlatformOrganizationDetail:
    require_platform_permission(db, principal.user, ORGANIZATIONS_VERIFY)
    org = service.load_organization(db, org_id)
    return service.set_verification(
        db, org, payload.status, payload.note, principal.user, client.ip
    )


@router.post("/organizations/{org_id}/suspend")
def suspend_organization(
    org_id: Uuid7,
    payload: ReasonRequest,
    principal: CurrentPrincipal,
    db: Db,
    client: Client,
) -> PlatformOrganizationDetail:
    require_platform_permission(db, principal.user, ORGANIZATIONS_SUSPEND)
    org = service.load_organization(db, org_id)
    return service.set_suspended(
        db, org, True, payload.reason, principal.user, client.ip
    )


@router.post("/organizations/{org_id}/unsuspend")
def unsuspend_organization(
    org_id: Uuid7,
    payload: NoteRequest,
    principal: CurrentPrincipal,
    db: Db,
    client: Client,
) -> PlatformOrganizationDetail:
    require_platform_permission(db, principal.user, ORGANIZATIONS_SUSPEND)
    org = service.load_organization(db, org_id)
    return service.set_suspended(
        db, org, False, payload.note, principal.user, client.ip
    )


@router.post("/organizations/{org_id}/hide")
def hide_organization(
    org_id: Uuid7,
    payload: ReasonRequest,
    principal: CurrentPrincipal,
    db: Db,
    client: Client,
) -> PlatformOrganizationDetail:
    require_platform_permission(db, principal.user, ORGANIZATIONS_HIDE)
    org = service.load_organization(db, org_id)
    return service.set_platform_hidden(
        db, org, True, payload.reason, principal.user, client.ip
    )


@router.post("/organizations/{org_id}/unhide")
def unhide_organization(
    org_id: Uuid7,
    payload: NoteRequest,
    principal: CurrentPrincipal,
    db: Db,
    client: Client,
) -> PlatformOrganizationDetail:
    require_platform_permission(db, principal.user, ORGANIZATIONS_HIDE)
    org = service.load_organization(db, org_id)
    return service.set_platform_hidden(
        db, org, False, payload.note, principal.user, client.ip
    )


@router.get("/admins")
def read_admins(principal: CurrentPrincipal, db: Db) -> list[PlatformAdminResponse]:
    require_platform_permission(db, principal.user, ADMINS_READ)
    return admins.list_admins(db)


@router.post("/admins", status_code=status.HTTP_201_CREATED)
def grant_admin(
    payload: AdminGrantRequest,
    principal: CurrentPrincipal,
    db: Db,
    client: Client,
) -> PlatformAdminResponse:
    require_platform_permission(db, principal.user, ADMINS_MANAGE)
    return admins.grant_admin(
        db, payload.email.lower(), payload.role, principal.user, client.ip
    )


@router.patch("/admins/{user_id}")
def change_admin_role(
    user_id: Uuid7,
    payload: AdminRoleRequest,
    principal: CurrentPrincipal,
    db: Db,
    client: Client,
) -> PlatformAdminResponse:
    require_platform_permission(db, principal.user, ADMINS_MANAGE)
    return admins.change_role(db, user_id, payload.role, principal.user, client.ip)


@router.delete("/admins/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_admin(
    user_id: Uuid7,
    principal: CurrentPrincipal,
    db: Db,
    client: Client,
) -> None:
    require_platform_permission(db, principal.user, ADMINS_MANAGE)
    admins.revoke_admin(db, user_id, principal.user, client.ip)


@router.get("/audit-logs/summary")
def read_audit_log_summary(
    principal: CurrentPrincipal,
    db: Db,
    days: Annotated[int, Query(ge=1, le=90)] = 30,
    org_id: uuid.UUID | None = None,
    actor_id: uuid.UUID | None = None,
) -> AuditLogSummary:
    require_platform_permission(db, principal.user, AUDIT_READ)
    return audit_summary(db, days=days, org_id=org_id, actor_id=actor_id)


@router.get("/audit-logs")
def read_audit_logs(
    principal: CurrentPrincipal,
    db: Db,
    action: Search = None,
    org_id: uuid.UUID | None = None,
    actor_id: uuid.UUID | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> AuditLogPage:
    require_platform_permission(db, principal.user, AUDIT_READ)
    return list_audit_logs(
        db,
        action=action,
        org_id=org_id,
        actor_id=actor_id,
        since=since,
        until=until,
        limit=limit,
        offset=offset,
    )
