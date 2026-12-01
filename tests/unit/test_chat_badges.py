"""The author badge rules need no database: who gets a role chip and who does not."""

import uuid

from src.chat.views import top_role
from src.organizations.role_schemas import MemberRoleBadge


def _role(name: str) -> MemberRoleBadge:
    return MemberRoleBadge(id=uuid.uuid7(), name=name, color="teal")


def test_owner_never_gets_a_role_chip_even_when_they_hold_roles() -> None:
    owner = uuid.uuid7()
    badges = {owner: [_role("Dieu phoi")]}
    assert top_role(badges, owner, owner) is None


def test_member_gets_the_first_badge_which_the_query_sorts_highest() -> None:
    member = uuid.uuid7()
    high = _role("Quan tri")
    low = _role("Ho tro")
    assert top_role({member: [high, low]}, member, uuid.uuid7()) == high


def test_member_without_roles_and_unknown_authors_get_nothing() -> None:
    member = uuid.uuid7()
    owner = uuid.uuid7()
    assert top_role({}, member, owner) is None
    assert top_role({member: []}, member, owner) is None


def test_a_missing_owner_never_hides_member_roles() -> None:
    member = uuid.uuid7()
    role = _role("Dieu phoi")
    assert top_role({member: [role]}, member, None) == role
