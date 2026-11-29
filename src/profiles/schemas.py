"""Response shapes of the public volunteer profile."""

import uuid
from decimal import Decimal

from pydantic import BaseModel


class ProfileOrganization(BaseModel):
    slug: str
    name: str
    # Relative path of the logo, served by GET /media/{id}/file. Null when unset.
    logo_url: str | None = None


class PublicProfileResponse(BaseModel):
    """What a viewer may see of another user.

    Contact details (phone, address, birth date) are never part of this shape.
    The email is included only when the owner opted in with email_visible, the
    details are visible to the viewer, and the viewer is a signed-in member;
    visitors never receive it. When the owner set the profile to private and
    the viewer is not the owner, only the identity fields are filled and
    details_visible is false.
    """

    id: uuid.UUID
    full_name: str
    # Relative path served by GET /media/{id}/file, or null.
    avatar_url: str | None
    # 'public' or 'private' as the owner chose; the owner always sees everything.
    visibility: str
    is_self: bool
    details_visible: bool
    bio: str | None = None
    interests: list[str] = []
    # Approved volunteer hours across every organization, summed from the ledger.
    total_hours: Decimal = Decimal(0)
    # Distinct activities with approved hours in the ledger.
    activities_joined: int = 0
    organizations: list[ProfileOrganization] = []
    # The account email, only when the owner opted in. Otherwise null.
    email: str | None = None
