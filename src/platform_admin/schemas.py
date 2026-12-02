"""Request and response bodies of the platform administration API."""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, StringConstraints

from src.validation import multi_line

Reason = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=5, max_length=1000),
    multi_line,
]
Note = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=1000),
    multi_line,
]
PlatformRoleCode = Literal["platform_admin", "platform_moderator"]
VerificationStatus = Literal["none", "pending", "verified"]


class StrictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PlatformAccessResponse(BaseModel):
    permissions: list[str]
    roles: list[str]
    bootstrap: bool


class PlatformStats(BaseModel):
    organizations_total: int
    organizations_active: int
    organizations_suspended: int
    organizations_deleted: int
    verification_pending: int
    organizations_verified: int
    organizations_hidden: int
    organizations_unlisted: int
    users_total: int
    activities_total: int
    posts_total: int
    users_suspended: int
    reports_open: int


class TrendMetric(BaseModel):
    current: int
    previous: int


class TrendDay(BaseModel):
    day: date
    users: int
    organizations: int
    activities: int


class PlatformTrends(BaseModel):
    days: int
    users: TrendMetric
    organizations: TrendMetric
    activities: TrendMetric
    by_day: list[TrendDay]
    oldest_pending_at: datetime | None


class PlatformOrganizationSummary(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    org_type: str
    status: str
    legal_status: str
    listed_publicly: bool
    platform_hidden: bool
    owner_id: uuid.UUID
    owner_name: str
    owner_email: str
    member_count: int
    activity_count: int
    created_at: datetime
    verified_at: datetime | None
    deleted_at: datetime | None


class PlatformOrganizationPage(BaseModel):
    items: list[PlatformOrganizationSummary]
    next_offset: int | None
    total: int


class LegalChecklist(BaseModel):
    """What verification needs, so the interface never re-implements the rule."""

    legal_name: bool
    identifier: bool
    representative: bool
    tax_code_free: bool
    ready: bool


class PlatformOrganizationDetail(PlatformOrganizationSummary):
    description: str | None
    join_policy: str
    email: str | None
    phone: str | None
    website: str | None
    address: str | None
    city: str | None
    legal_name: str | None
    tax_code: str | None
    license_number: str | None
    legal_rep_name: str | None
    legal_rep_position: str | None
    verified_by: uuid.UUID | None
    verified_by_name: str | None
    legal_checklist: LegalChecklist | None = None
    open_reports: int = 0
    open_activity_count: int
    volunteer_hours: float


class VerificationUpdateRequest(StrictRequest):
    status: VerificationStatus
    note: Note | None = None


class ReasonRequest(StrictRequest):
    reason: Reason


class NoteRequest(StrictRequest):
    note: Note | None = None


class AdminGrantRequest(StrictRequest):
    email: str
    role: PlatformRoleCode
    expires_at: AwareDatetime | None = None


class AdminRoleRequest(StrictRequest):
    role: PlatformRoleCode


class PlatformAdminResponse(BaseModel):
    user_id: uuid.UUID
    email: str
    full_name: str
    roles: list[str]
    bootstrap: bool
    granted_at: datetime | None
    expires_at: datetime | None
    last_login_at: datetime | None = None


class AuditLogResponse(BaseModel):
    log_id: uuid.UUID
    occurred_at: datetime
    actor_id: uuid.UUID | None
    actor_name: str | None
    actor_email: str | None
    org_id: uuid.UUID | None
    organization_name: str | None
    organization_slug: str | None
    action: str
    resource_type: str | None
    resource_id: uuid.UUID | None
    target_name: str | None
    target_email: str | None
    result: str
    ip: str | None
    metadata: dict | None


class AuditLogPage(BaseModel):
    items: list[AuditLogResponse]
    next_offset: int | None
    total: int


class AuditActionCount(BaseModel):
    action: str
    count: int


class AuditDayCount(BaseModel):
    day: date
    count: int


class AuditLogSummary(BaseModel):
    days: int
    total: int
    actors: int
    action_types: int
    by_action: list[AuditActionCount]
    by_day: list[AuditDayCount]
