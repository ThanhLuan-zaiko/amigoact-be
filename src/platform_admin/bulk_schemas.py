"""Bodies of the bulk moderation route."""

import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from src.platform_admin.schemas import Note, StrictRequest
from src.validation import Uuid7

BulkAction = Literal["verify", "reject", "suspend", "unsuspend", "hide", "unhide"]
MAX_BULK = 50


class BulkModerationRequest(StrictRequest):
    action: BulkAction
    org_ids: Annotated[list[Uuid7], Field(min_length=1, max_length=MAX_BULK)]
    # A reason for suspend and hide (at least 5 characters), a note otherwise.
    reason: Note | None = None


class BulkItemResult(BaseModel):
    org_id: uuid.UUID
    ok: bool
    code: str | None = None


class BulkModerationResult(BaseModel):
    results: list[BulkItemResult]
    succeeded: int
    failed: int
