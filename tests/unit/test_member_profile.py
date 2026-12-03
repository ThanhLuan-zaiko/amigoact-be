"""Who reads member profiles, how hours add up, and which activities certify."""

import uuid
from decimal import Decimal

from src.activities.rules import CANCELLED, COMPLETED, DRAFT, PUBLISHED
from src.certificates.service import CERTIFIABLE
from src.organizations.access import Access
from src.organizations.member_profile import can_read_profiles, hours_by_activity
from src.organizations.permissions import ALL


def test_owner_and_member_managers_read_profiles() -> None:
    assert can_read_profiles(Access(status="active", role="owner", permissions=ALL))
    for code in ("members.remove", "applications.review"):
        access = Access(status="active", role="admin", permissions=frozenset({code}))
        assert can_read_profiles(access)


def test_other_roles_and_plain_members_do_not() -> None:
    poster = Access(status="active", role="admin", permissions=frozenset({"posts.pin"}))
    member = Access(status="active", role="member")

    assert not can_read_profiles(poster)
    assert not can_read_profiles(member)


def test_hours_add_up_per_activity_and_skip_rows_without_one() -> None:
    first, second = uuid.uuid4(), uuid.uuid4()
    rows = [
        (first, Decimal("4.5")),
        (first, Decimal(-1)),
        (second, Decimal(2)),
        (None, Decimal(10)),
    ]

    assert hours_by_activity(rows) == {first: 3.5, second: 2.0}


def test_completed_and_cancelled_activities_certify() -> None:
    assert COMPLETED in CERTIFIABLE
    assert CANCELLED in CERTIFIABLE
    assert PUBLISHED not in CERTIFIABLE
    assert DRAFT not in CERTIFIABLE
