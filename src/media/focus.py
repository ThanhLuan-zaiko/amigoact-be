"""The focal point of a picture: the spot every crop keeps in view.

Stored in media_assets.metadata_json as {"focus": {"x": .., "y": ..}, "focus_source":
"auto" | "user"}. x and y run from 0 to 1, measured from the top left of the upright
picture. The upload guesses one (images.guess_focus); the uploader may correct it.
"""

from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

from src.models.media import MediaAsset
from src.validation import StrictFloat

AUTO = "auto"
USER = "user"

Fraction = Annotated[StrictFloat, Field(ge=0, le=1)]


class Focus(BaseModel):
    x: float
    y: float


class CardPicture(BaseModel):
    """A picture on a list card: a path served by GET /media/{id}/file and its focus."""

    url: str
    focus: Focus | None = None


class FocusRequest(BaseModel):
    # Not StrictRequest: organizations.schemas imports Focus, so that would be a cycle.
    model_config = ConfigDict(extra="forbid")

    x: Fraction
    y: Fraction


def focus_of(asset: MediaAsset | None) -> Focus | None:
    """The stored focal point, or None for video, older uploads, and bad data."""
    if asset is None:
        return None
    value = (asset.metadata_json or {}).get("focus")
    if not isinstance(value, dict):
        return None
    x, y = value.get("x"), value.get("y")
    if not isinstance(x, int | float) or not isinstance(y, int | float):
        return None
    if not (0 <= x <= 1 and 0 <= y <= 1):
        return None
    return Focus(x=float(x), y=float(y))


def with_focus(
    metadata: dict[str, Any] | None, x: float, y: float, source: str
) -> dict[str, Any]:
    """A new dict, so SQLAlchemy sees the JSONB column change."""
    return {
        **(metadata or {}),
        "focus": {"x": round(x, 3), "y": round(y, 3)},
        "focus_source": source,
    }
