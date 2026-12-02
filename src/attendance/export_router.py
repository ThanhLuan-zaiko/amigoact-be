"""CSV downloads for an organization's managers. Read-only, so nothing is emitted."""

from typing import Annotated

from fastapi import APIRouter, Path, Query
from fastapi.responses import Response

from src.activities import service as activity_service
from src.attendance import exports
from src.auth.deps import CurrentPrincipal, Db
from src.csv_export import csv_response
from src.organizations.access import require_permission
from src.organizations.permissions import ACTIVITIES_REGISTRATIONS, ATTENDANCE_HOURS
from src.organizations.service import load_organization
from src.validation import IsoDate, Uuid7

router = APIRouter(tags=["exports"])

Slug = Annotated[str, Path(pattern=r"^[A-Za-z0-9-]{1,80}$")]


@router.get("/activities/{activity_id}/registrations/export")
def export_registrations(
    activity_id: Uuid7, principal: CurrentPrincipal, db: Db
) -> Response:
    """Every registration of the activity, with check-in, hours, and certificate."""
    activity = activity_service.load_activity(db, activity_id)
    activity_service.require_activity_manager(
        db, activity, principal.user.id, ACTIVITIES_REGISTRATIONS
    )
    return csv_response(exports.registrations_csv(db, activity.id), "registrations")


@router.get("/organizations/{slug}/hours/export")
def export_org_hours(
    slug: Slug,
    principal: CurrentPrincipal,
    db: Db,
    start: Annotated[IsoDate | None, Query(alias="from")] = None,
    end: Annotated[IsoDate | None, Query(alias="to")] = None,
) -> Response:
    """Each volunteer's hours in the organization over the range."""
    org = load_organization(db, slug)
    require_permission(db, org, principal.user.id, ATTENDANCE_HOURS)
    body, first, last = exports.org_hours_csv(db, org.id, start=start, end=end)
    return csv_response(body, exports.export_name("volunteer-hours", first, last))
