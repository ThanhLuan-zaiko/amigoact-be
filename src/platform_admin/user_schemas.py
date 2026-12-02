"""Bodies of the platform account routes."""

import uuid
from datetime import datetime

from pydantic import BaseModel


class PlatformUserSummary(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    status: str
    account_type: str
    email_verified: bool
    created_at: datetime
    last_login_at: datetime | None
    organization_count: int
    platform_roles: list[str]


class PlatformUserPage(BaseModel):
    items: list[PlatformUserSummary]
    next_offset: int | None
    total: int


class PlatformUserMembership(BaseModel):
    org_id: uuid.UUID
    name: str
    slug: str
    org_status: str
    member_status: str | None
    is_owner: bool
    joined_at: datetime | None


class PlatformUserDetail(PlatformUserSummary):
    phone: str | None
    profile_visibility: str
    last_seen_at: datetime | None
    active_sessions: int
    reports_filed: int
    memberships: list[PlatformUserMembership]
