"""Create or repair the first platform administrator from .env values.

Dry run by default. Run with --apply to write. The email comes from
PLATFORM_ADMIN_EMAILS (the first entry, or --email), the password from
PLATFORM_ADMIN_PASSWORD, and the display name from PLATFORM_ADMIN_FULL_NAME.
"""

import argparse
import sys

from sqlalchemy.orm import Session

from src.config import get_platform_settings, get_settings
from src.database import create_database_engine
from src.platform_admin.bootstrap import (
    choose_bootstrap_email,
    provision_platform_admin,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="create or update the administrator account",
    )
    parser.add_argument(
        "--email",
        help="one email from PLATFORM_ADMIN_EMAILS; default is the first entry",
    )
    parser.add_argument(
        "--reset-password",
        action="store_true",
        help="replace the password when the account already exists",
    )
    args = parser.parse_args()

    settings = get_platform_settings()
    try:
        email = choose_bootstrap_email(settings.platform_admin_emails, args.email)
    except ValueError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1

    print(f"Platform administrator email: {email}")
    if not args.apply:
        print(
            "Dry run: nothing was changed. Run with --apply to provision the account."
        )
        return 0
    if not settings.platform_admin_password:
        print("Error: PLATFORM_ADMIN_PASSWORD is empty", file=sys.stderr)
        return 1

    engine = create_database_engine(get_settings().database_url)
    try:
        with Session(engine) as db:
            try:
                result = provision_platform_admin(
                    db,
                    email=email,
                    password=settings.platform_admin_password,
                    full_name=settings.platform_admin_full_name,
                    reset_password=args.reset_password,
                )
                db.commit()
            except Exception:
                db.rollback()
                raise
    except ValueError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    finally:
        engine.dispose()

    print("Platform administrator provisioned.")
    print(f"  user id: {result.user_id}")
    print(f"  account: {'created' if result.created else 'already existed'}")
    print(f"  password: {'set' if result.password_changed else 'unchanged'}")
    print(
        "  email verification: "
        f"{'set' if result.verification_changed else 'already present'}"
    )
    print(
        "  platform_admin role: "
        f"{'granted or reactivated' if result.role_changed else 'already active'}"
    )
    print("Remove PLATFORM_ADMIN_PASSWORD from .env now if it is no longer needed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
