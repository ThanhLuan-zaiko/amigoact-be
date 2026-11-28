"""Permissions and fixed roles of the platform administration center."""

from typing import Final

ORGANIZATIONS_READ: Final = "platform.organizations.read"
ORGANIZATIONS_VERIFY: Final = "platform.organizations.verify"
ORGANIZATIONS_SUSPEND: Final = "platform.organizations.suspend"
ORGANIZATIONS_HIDE: Final = "platform.organizations.hide"
ADMINS_READ: Final = "platform.admins.read"
ADMINS_MANAGE: Final = "platform.admins.manage"
AUDIT_READ: Final = "platform.audit.read"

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
}
ALL: Final = frozenset(CATALOG)
MODERATOR_PERMISSIONS: Final = frozenset(
    {
        ORGANIZATIONS_READ,
        ORGANIZATIONS_VERIFY,
        ORGANIZATIONS_SUSPEND,
        ORGANIZATIONS_HIDE,
        AUDIT_READ,
    }
)
