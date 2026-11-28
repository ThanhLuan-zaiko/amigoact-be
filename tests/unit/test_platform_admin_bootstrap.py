"""Unit tests for platform administrator provisioning helpers."""

import pytest

from src.platform_admin.bootstrap import (
    choose_bootstrap_email,
    configured_emails,
    validate_new_account,
)


def test_configured_emails_normalizes_and_deduplicates() -> None:
    assert configured_emails(
        " Admin@example.com, staff@example.com, admin@example.com "
    ) == (
        "admin@example.com",
        "staff@example.com",
    )


def test_choose_email_defaults_to_first_and_accepts_configured_email() -> None:
    raw = "first@example.com, second@example.com"
    assert choose_bootstrap_email(raw) == "first@example.com"
    assert choose_bootstrap_email(raw, " Second@example.com ") == "second@example.com"


def test_choose_email_rejects_an_email_outside_the_bootstrap_list() -> None:
    with pytest.raises(ValueError, match="not in PLATFORM_ADMIN_EMAILS"):
        choose_bootstrap_email("first@example.com", "other@example.com")


def test_password_is_required_for_a_new_account() -> None:
    with pytest.raises(ValueError, match="PLATFORM_ADMIN_PASSWORD"):
        validate_new_account("admin@example.com", "", "Platform Admin")
