"""The profile of one member, read by the people who manage members."""

import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field

from src.organizations.role_schemas import MemberRoleBadge
from src.organizations.schemas import OrgRole


class MemberStats(BaseModel):
    """Totals inside this organization only."""

    activities_attended: int
    hours: float
    certificates: int


class MemberActivity(BaseModel):
    """One registration of the member for an activity of this organization."""

    registration_id: uuid.UUID
    activity_id: uuid.UUID
    activity_title: str
    activity_status: str
    start_at: datetime | None
    shift_title: str | None
    status: str
    # Approved hours of the activity, summed over every ledger entry.
    hours: float
    # The valid certificate of the activity, or null.
    certificate_serial: str | None


class MemberDetail(BaseModel):
    """Contact and profile details are shown here only, never in the member list."""

    user_id: uuid.UUID
    full_name: str
    avatar_url: str | None
    role: OrgRole
    roles: list[MemberRoleBadge] = Field(default_factory=list)
    joined_at: datetime | None
    email: str
    phone: str | None
    date_of_birth: date | None
    gender: str | None
    address: str | None
    bio: str | None
    interests: list[str]
    stats: MemberStats
    # Newest first, at most HISTORY_LIMIT rows; history_total counts them all.
    history: list[MemberActivity]
    history_total: int
