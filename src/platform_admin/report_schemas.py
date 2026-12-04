"""Bodies of the report routes: filing a report and working the queue."""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, StringConstraints

from src.platform_admin.schemas import Note, StrictRequest
from src.validation import Uuid7, multi_line

ReportTarget = Literal["organization", "post", "comment", "user"]
ReportReason = Literal[
    "spam", "scam", "harassment", "inappropriate", "misinformation", "other"
]
# What the platform does to the content while resolving a report. "none" closes
# the report only, for a decision already carried out elsewhere.
ReportAction = Literal[
    "none",
    "hide_organization",
    "suspend_organization",
    "hide_post",
    "delete_comment",
    "suspend_user",
]
Details = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=1000),
    multi_line,
]


class ReportCreateRequest(StrictRequest):
    target_type: ReportTarget
    target_id: Uuid7
    reason: ReportReason
    details: Details | None = None


class ReportCreated(BaseModel):
    id: uuid.UUID
    status: str


class ReportDecisionRequest(StrictRequest):
    note: Note | None = None


class ReportResolveRequest(StrictRequest):
    """An action other than "none" needs a note of at least 5 characters: the
    owner of the content reads it as the reason."""

    note: Note | None = None
    action: ReportAction = "none"


class PlatformReport(BaseModel):
    id: uuid.UUID
    target_type: str
    target_id: uuid.UUID
    target_label: str | None
    target_available: bool
    context_id: uuid.UUID | None = None
    org_id: uuid.UUID | None
    organization_name: str | None
    organization_slug: str | None
    reason: str
    details: str | None
    status: str
    reporter_id: uuid.UUID | None
    reporter_name: str | None
    created_at: datetime
    handled_by_name: str | None
    handled_at: datetime | None
    resolution_note: str | None
    action: str | None
    open_on_target: int
    # Whose content it is, and how many of their contents the platform already
    # found in breach (resolved reports, counted once per content).
    target_owner_id: uuid.UUID | None
    target_owner_name: str | None
    owner_violations: int


class PlatformReportPage(BaseModel):
    items: list[PlatformReport]
    next_offset: int | None
    total: int


class ReportDecision(BaseModel):
    closed: int
    action: str | None = None
    # How many people who filed the closed reports were told the outcome.
    notified: int = 0
