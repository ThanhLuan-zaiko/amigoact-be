"""Regression tests for the last-administrator guard.

The guard used to trust any configured bootstrap email as a safety net, even
when no such user could sign in, because it never checked registration or
verification. These tests lock in that only an effective bootstrap
administrator counts.
"""

import uuid
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import insert, select
from sqlalchemy.orm import Session

import src.platform_admin.access as platform_access
from src.app import app
from src.models.auth import User
from src.models.organizations import Role
from src.models.platform import PlatformUserRole
from src.platform_admin import admins as admin_service
from tests.conftest import ApiContext


def patch_bootstrap_emails(monkeypatch: pytest.MonkeyPatch, emails: str) -> None:
    monkeypatch.setattr(
        platform_access,
        "get_platform_settings",
        lambda: SimpleNamespace(platform_admin_emails=emails),
    )


def make_sole_admin(api: ApiContext, name: str) -> str:
    target = api.register(name)
    with app.state.engine.begin() as connection:
        role_id = connection.scalar(
            select(Role.id).where(Role.org_id.is_(None), Role.code == "platform_admin")
        )
        assert role_id is not None
        connection.execute(
            insert(PlatformUserRole).values(
                user_id=target["user"]["id"], role_id=role_id
            )
        )
    return str(target["user"]["id"])


def attempt_revoke(
    api: ApiContext, monkeypatch: pytest.MonkeyPatch, target_id: str
) -> HTTPException | None:
    """Revoke through the service with the target as the last administrator.

    Tests share one database, so grants left by other tests make the real
    remaining count nonzero; it is stubbed to zero to recreate the "last
    administrator" situation the bug lived in.
    """
    monkeypatch.setattr(admin_service, "_count_remaining_admins", lambda db, user_id: 0)
    actor_email = api.email("actor")
    with Session(app.state.engine) as db:
        actor = db.scalar(select(User).where(User.email == actor_email))
        assert actor is not None
        try:
            admin_service.revoke_admin(
                db, uuid.UUID(target_id), actor, None, "Ly do kiem duyet"
            )
        except HTTPException as exc:
            return exc
    return None


def grant_still_exists(target_id: str) -> bool:
    with Session(app.state.engine) as db:
        row = db.scalar(
            select(PlatformUserRole).where(PlatformUserRole.user_id == target_id)
        )
    return row is not None


def test_unverified_bootstrap_user_is_no_safety_net(
    api: ApiContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The exact hole: the email is configured and even registered, but the
    user never verified it, so nobody can sign in with bootstrap access."""
    unverified = api.register("dead-bootstrap", verified=False)
    patch_bootstrap_emails(monkeypatch, unverified["user"]["email"])
    api.register("actor")
    target_id = make_sole_admin(api, "sole-admin")

    error = attempt_revoke(api, monkeypatch, target_id)

    assert error is not None
    assert error.status_code == 409
    assert error.detail == "platform_last_admin"
    assert grant_still_exists(target_id)


def test_never_registered_bootstrap_email_is_no_safety_net(
    api: ApiContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    patch_bootstrap_emails(monkeypatch, "ghost@example.com")
    api.register("actor")
    target_id = make_sole_admin(api, "sole-admin")

    error = attempt_revoke(api, monkeypatch, target_id)

    assert error is not None
    assert error.detail == "platform_last_admin"
    assert grant_still_exists(target_id)
