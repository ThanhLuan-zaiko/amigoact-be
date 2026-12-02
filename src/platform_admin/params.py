"""Query parameters shared by the platform routes."""

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import Depends, Query

from src.platform_admin.queries import OrgFilters
from src.validation import validation_failure

Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=100_000)]
Search = Annotated[str | None, Query(max_length=100, pattern=r"^[^\x00-\x1f\x7f]*$")]
Direction = Literal["asc", "desc"]


def org_filters(
    q: Search = None,
    state: Literal["all", "active", "suspended", "deleted"] = "all",
    legal_status: Literal["all", "none", "pending", "verified"] = "all",
    visibility: Literal["all", "public", "hidden", "unlisted"] = "all",
    org_type: Literal["all", "organization", "club", "group", "business"] = "all",
    created_from: date | None = None,
    created_to: date | None = None,
    sort: Literal[
        "created_at", "name", "member_count", "activity_count", "verified_at"
    ] = "created_at",
    dir: Direction = "desc",
) -> OrgFilters:
    if created_from and created_to and created_from > created_to:
        raise validation_failure({"created_to": "date_range_invalid"}, "query")
    return OrgFilters(
        search=q,
        state=state,
        legal_status=legal_status,
        visibility=visibility,
        org_type=org_type,
        created_from=created_from,
        created_to=created_to,
        sort=sort,
        direction=dir,
    )


OrgFilterParams = Annotated[OrgFilters, Depends(org_filters)]


class AuditFilterParams:
    """The audit log filters, shared by the list and the export."""

    def __init__(
        self,
        action: Search = None,
        org_id: uuid.UUID | None = None,
        actor_id: uuid.UUID | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        result: Literal["allowed", "denied"] | None = None,
    ) -> None:
        self.action = action
        self.org_id = org_id
        self.actor_id = actor_id
        self.since = since
        self.until = until
        self.result = result
