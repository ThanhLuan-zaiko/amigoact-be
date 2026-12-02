"""Integration tests for revoking platform administrators."""

import uuid
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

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

Bearer = Callable[[str], dict[str, str]]


def patch_bootstrap_emails(monkeypatch: pytest.MonkeyPatch, emails: str) -> None:
    monkeypatch.setattr(
        platform_access,
        "get_platform_settings",
        lambda: SimpleNamespace(platform_admin_emails=emails),
    )


def platform_role_id(connection: Any, code: str) -> Any:
    role_id = connection.scalar(
        select(Role.id).where(Role.org_id.is_(None), Role.code == code)
    )
    assert role_id is not None
    return role_id


def grant_platform_admin(user_id: str) -> None:
    with app.state.engine.begin() as connection:
        connection.execute(
            insert(PlatformUserRole).values(
                user_id=user_id,
                role_id=platform_role_id(connection, "platform_admin"),
            )
        )


def grant_count(user_id: str) -> int:
    with app.state.engine.begin() as connection:
        rows = connection.execute(
            select(PlatformUserRole).where(PlatformUserRole.user_id == user_id)
        ).all()
    return len(rows)


def test_bootstrap_admin_revokes_the_only_db_admin(
    api: ApiContext, bearer: Bearer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A verified bootstrap administrator is the safety net, so the revoke passes."""
    root = api.register("bootstrap-root")
    patch_bootstrap_emails(monkeypatch, root["user"]["email"])
    target = api.register("db-admin")
    grant_platform_admin(target["user"]["id"])

    response = api.client.request(
        "DELETE",
        f"/platform/admins/{target['user']['id']}",
        headers=bearer(root["tokens"]["access_token"]),
        json={"reason": "Ly do kiem duyet"},
    )

    assert response.status_code == 204, response.text
    assert grant_count(target["user"]["id"]) == 0


def test_revoke_between_two_db_admins_stays_allowed(
    api: ApiContext, bearer: Bearer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One administrator remains after the revoke, so no safety net is needed."""
    patch_bootstrap_emails(monkeypatch, "never-registered@example.com")
    actor = api.register("actor-admin")
    target = api.register("target-admin")
    grant_platform_admin(actor["user"]["id"])
    grant_platform_admin(target["user"]["id"])

    response = api.client.request(
        "DELETE",
        f"/platform/admins/{target['user']['id']}",
        headers=bearer(actor["tokens"]["access_token"]),
        json={"reason": "Ly do kiem duyet"},
    )

    assert response.status_code == 204, response.text
    assert grant_count(target["user"]["id"]) == 0
    assert grant_count(actor["user"]["id"]) == 1


def fetch_user(email: str) -> User:
    with Session(app.state.engine) as db:
        user = db.scalar(select(User).where(User.email == email))
        assert user is not None
        return user


def revoke_in_service(
    monkeypatch: pytest.MonkeyPatch, actor: User, target_id: str, remaining: int
) -> HTTPException | None:
    """Call the service directly with the remaining-admin count controlled.

    Two seams are controlled, and both need a word of explanation:

    - The HTTP layer cannot reach the guard today, because revoking the last
      administrator requires a bootstrap actor, who is the safety net. The
      guard protects the service invariant itself, so it is tested here.
    - Integration tests share one database, so grants left by other tests make
      the real count nonzero. The count query is a thin select whose shape is
      exercised for real in the HTTP tests above; here it is stubbed so the
      "last administrator" situation can exist at all.
    """
    monkeypatch.setattr(
        admin_service, "_count_remaining_admins", lambda db, user_id: remaining
    )
    with Session(app.state.engine) as db:
        try:
            admin_service.revoke_admin(
                db, uuid.UUID(target_id), actor, None, "Ly do kiem duyet"
            )
        except HTTPException as exc:
            return exc
    return None


def test_service_blocks_last_admin_revoke_with_dead_bootstrap_email(
    api: ApiContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    patch_bootstrap_emails(monkeypatch, "never-registered@example.com")
    actor = fetch_user(api.register("service-actor")["user"]["email"])
    target = api.register("sole-admin")
    grant_platform_admin(target["user"]["id"])

    error = revoke_in_service(monkeypatch, actor, target["user"]["id"], remaining=0)

    assert error is not None
    assert error.status_code == 409
    assert error.detail == "platform_last_admin"
    assert grant_count(target["user"]["id"]) == 1


def test_service_allows_last_admin_revoke_with_live_bootstrap_email(
    api: ApiContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = api.register("live-bootstrap")
    patch_bootstrap_emails(monkeypatch, root["user"]["email"])
    actor = fetch_user(root["user"]["email"])
    target = api.register("sole-admin")
    grant_platform_admin(target["user"]["id"])

    error = revoke_in_service(monkeypatch, actor, target["user"]["id"], remaining=0)

    assert error is None
    assert grant_count(target["user"]["id"]) == 0


def test_service_allows_revoke_while_another_admin_remains(
    api: ApiContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    patch_bootstrap_emails(monkeypatch, "")
    actor = fetch_user(api.register("service-actor")["user"]["email"])
    target = api.register("one-of-two-admins")
    grant_platform_admin(target["user"]["id"])

    error = revoke_in_service(monkeypatch, actor, target["user"]["id"], remaining=1)

    assert error is None
    assert grant_count(target["user"]["id"]) == 0
