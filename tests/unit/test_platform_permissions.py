"""Unit checks for the platform permission catalog."""

from pathlib import Path

from src.platform_admin.permissions import ALL, CATALOG, MODERATOR_PERMISSIONS


def test_platform_permissions_are_seeded() -> None:
    schema = Path("schema.sql").read_text(encoding="utf-8")
    for code in ALL:
        assert code in schema


def test_moderator_cannot_manage_administrators() -> None:
    assert "platform.admins.manage" not in MODERATOR_PERMISSIONS
    assert "platform.admins.manage" in ALL


def test_every_platform_permission_is_in_the_platform_module() -> None:
    assert set(CATALOG.values()) == {"platform"}
