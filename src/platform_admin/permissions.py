"""Permissions and fixed roles of the platform administration center."""

from typing import Final

ORGANIZATIONS_READ: Final = "platform.organizations.read"
ORGANIZATIONS_VERIFY: Final = "platform.organizations.verify"
ORGANIZATIONS_SUSPEND: Final = "platform.organizations.suspend"
ORGANIZATIONS_HIDE: Final = "platform.organizations.hide"
ADMINS_READ: Final = "platform.admins.read"
ADMINS_MANAGE: Final = "platform.admins.manage"
AUDIT_READ: Final = "platform.audit.read"
USERS_READ: Final = "platform.users.read"
USERS_SUSPEND: Final = "platform.users.suspend"
REPORTS_READ: Final = "platform.reports.read"
REPORTS_MANAGE: Final = "platform.reports.manage"
SYSTEM_READ: Final = "platform.system.read"

ADMIN_ROLE: Final = "platform_admin"
MODERATOR_ROLE: Final = "platform_moderator"
ROLE_CODES: Final = (ADMIN_ROLE, MODERATOR_ROLE)

CATALOG: Final[dict[str, str]] = {
    ORGANIZATIONS_READ: "platform",
    ORGANIZATIONS_VERIFY: "platform",
    ORGANIZATIONS_SUSPEND: "platform",
    ORGANIZATIONS_HIDE: "platform",
    ADMINS_READ: "platform",
    ADMINS_MANAGE: "platform",
    AUDIT_READ: "platform",
    USERS_READ: "platform",
    USERS_SUSPEND: "platform",
    REPORTS_READ: "platform",
    REPORTS_MANAGE: "platform",
    SYSTEM_READ: "platform",
}
ALL: Final = frozenset(CATALOG)
# Moderators review organizations, people, and reports. Locking an account,
# managing administrators, and reading system health stay with administrators.
MODERATOR_PERMISSIONS: Final = frozenset(
    {
        ORGANIZATIONS_READ,
        ORGANIZATIONS_VERIFY,
        ORGANIZATIONS_SUSPEND,
        ORGANIZATIONS_HIDE,
        AUDIT_READ,
        USERS_READ,
        REPORTS_READ,
        REPORTS_MANAGE,
    }
)
