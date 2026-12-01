from tests.activity_helpers import Bearer, make_org, published, sign_up, user
from tests.conftest import ApiContext


def test_owner_is_not_left_pending_on_their_own_activity(
    api: ApiContext, bearer: Bearer
) -> None:
    # Regression guard: reviewers used to have to approve their own registration.
    owner, _ = user(api, bearer, "owner")
    activity = published(api, owner, make_org(api, owner), requires_approval=True)

    result = sign_up(api, owner, activity["id"])

    assert result["status"] == "approved"


def test_ordinary_volunteer_still_needs_review(api: ApiContext, bearer: Bearer) -> None:
    owner, _ = user(api, bearer, "owner")
    volunteer, _ = user(api, bearer, "volunteer")
    activity = published(api, owner, make_org(api, owner), requires_approval=True)

    result = sign_up(api, volunteer, activity["id"])

    assert result["status"] == "pending"
