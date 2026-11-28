"""Unit tests for the pure decision logic behind platform admin revocation."""

from src.platform_admin.admins import last_admin_revoke_blocked


def test_blocked_when_no_admin_remains_and_no_bootstrap_net() -> None:
    assert last_admin_revoke_blocked(0, False) is True


def test_allowed_when_another_admin_remains() -> None:
    assert last_admin_revoke_blocked(1, False) is False
    assert last_admin_revoke_blocked(3, False) is False


def test_allowed_when_a_bootstrap_safety_net_exists() -> None:
    assert last_admin_revoke_blocked(0, True) is False


def test_allowed_when_both_admins_and_a_net_exist() -> None:
    assert last_admin_revoke_blocked(2, True) is False
