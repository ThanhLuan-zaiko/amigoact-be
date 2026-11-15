"""Response bodies of the hour statistics."""

import uuid
from datetime import date

from pydantic import BaseModel

from src.attendance.schemas import TermHours
from src.attendance.stats_rules import Bucket


class HourTotals(BaseModel):
    """`awarded` counts attendance and manual entries; `adjusted` is their corrections."""

    total: float
    awarded: float
    adjusted: float
    activities: int
    organizations: int


class PeriodHours(BaseModel):
    period: date
    awarded: float
    adjusted: float


class OrganizationHours(BaseModel):
    org_id: uuid.UUID | None
    name: str | None
    hours: float


class AttendanceSummary(BaseModel):
    """Registrations of finished activities: attended, or approved but never came."""

    attended: int
    absent: int
    rate: float | None


class MyHourStats(BaseModel):
    start: date
    end: date
    bucket: Bucket
    totals: HourTotals
    series: list[PeriodHours]
    by_organization: list[OrganizationHours]
    other_organizations: float
    by_term: list[TermHours]
    attendance: AttendanceSummary


class OrgHourTotals(BaseModel):
    """`adjustments` is how many corrections were made; `adjusted` is their sum."""

    total: float
    awarded: float
    adjusted: float
    adjustments: int
    activities: int
    volunteers: int


class ActivityHours(BaseModel):
    activity_id: uuid.UUID | None
    title: str | None
    hours: float


class VolunteerHours(BaseModel):
    user_id: uuid.UUID
    full_name: str
    hours: float


class OrgHourStats(BaseModel):
    start: date
    end: date
    bucket: Bucket
    totals: OrgHourTotals
    series: list[PeriodHours]
    by_activity: list[ActivityHours]
    other_activities: float
    top_volunteers: list[VolunteerHours]
    by_term: list[TermHours]
    attendance: AttendanceSummary
