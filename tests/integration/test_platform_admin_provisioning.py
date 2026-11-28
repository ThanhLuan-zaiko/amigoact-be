"""Integration tests for the platform administrator provisioning helper."""

from sqlalchemy.orm import Session

from src.app import app
from src.auth.passwords import verify_password
from src.models.auth import User
from src.platform_admin.bootstrap import provision_platform_admin
from tests.conftest import PASSWORD, ApiContext

NEW_PASSWORD = "Better-Horse-8-Battery"


def test_provision_creates_verified_admin_and_is_idempotent(api: ApiContext) -> None:
    email = api.email("seeded-platform-admin")
    with Session(app.state.engine) as db:
        first = provision_platform_admin(
            db,
            email=email,
            password=PASSWORD,
            full_name="Platform Admin",
        )
        db.commit()

    assert first.created is True
    assert first.password_changed is True
    assert first.verification_changed is True
    assert first.role_changed is True

    with Session(app.state.engine) as db:
        user = db.get(User, first.user_id)
        assert user is not None
        assert user.email_verified_at is not None
        assert verify_password(user.password_hash, PASSWORD)

        second = provision_platform_admin(
            db,
            email=email,
            password=NEW_PASSWORD,
            full_name="Platform Admin",
        )
        db.commit()
    assert second.created is False
    assert second.password_changed is False
    assert second.verification_changed is False
    assert second.role_changed is False

    response = api.client.post(
        "/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert response.status_code == 200, response.text

    with Session(app.state.engine) as db:
        reset = provision_platform_admin(
            db,
            email=email,
            password=NEW_PASSWORD,
            full_name="Platform Admin",
            reset_password=True,
        )
        db.commit()
        user = db.get(User, first.user_id)
        assert user is not None
        assert verify_password(user.password_hash, NEW_PASSWORD)
    assert reset.password_changed is True
