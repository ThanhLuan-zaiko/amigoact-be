"""Reading the public profile of another user.

Visitors may read a public profile like the members do, except that contact
details stay member-only: the email never reaches an anonymous viewer.
"""

from fastapi import APIRouter, status

from src.auth.deps import Db, OptionalPrincipal
from src.auth.errors import api_error
from src.models.auth import User
from src.profiles.schemas import PublicProfileResponse
from src.profiles.service import build_profile
from src.validation import Uuid7

router = APIRouter(tags=["profiles"])


@router.get("/users/{user_id}")
def read_profile(
    user_id: Uuid7, principal: OptionalPrincipal, db: Db
) -> PublicProfileResponse:
    user = db.get(User, user_id)
    if user is None or user.status != "active":
        raise api_error(status.HTTP_404_NOT_FOUND, "user_not_found")
    viewer_id = principal.user.id if principal else None
    return build_profile(db, user, viewer_id)
