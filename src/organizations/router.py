"""Routes for organizations and their members."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, status

from src.auth.deps import Client, CurrentPrincipal, Db, OptionalPrincipal
from src.notifications.delivery import deliver_emails
from src.organizations import (
    deletion,
    member_admin,
    member_profile,
    membership,
    purge,
    service,
    signals,
    verification,
)
from src.organizations.access import require_member, require_owner, require_permission
from src.organizations.member_schemas import MemberDetail
from src.organizations.permissions import (
    APPLICATIONS_REVIEW,
    MEMBERS_REMOVE,
    ORGANIZATION_UPDATE,
)
from src.organizations.schemas import (
    ApplicationPage,
    DeletedOrganization,
    JoinRequest,
    MemberPage,
    MemberRemoveRequest,
    MemberRoleRequest,
    MyOrganization,
    OrganizationCreateRequest,
    OrganizationDetail,
    OrganizationPage,
    OrganizationUpdateRequest,
    ViewerMembership,
)
from src.posts.pictures import org_post_pictures
from src.validation import Uuid7

router = APIRouter(
    prefix="/organizations",
    tags=["organizations"],
    dependencies=[Depends(deliver_emails)],
)

Slug = Annotated[str, Path(pattern=r"^[A-Za-z0-9-]{1,80}$")]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=100_000)]
# The pattern rejects control characters. PostgreSQL does not accept NUL in text.
Search = Annotated[str | None, Query(max_length=100, pattern=r"^[^\x00-\x1f\x7f]*$")]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_organization(
    payload: OrganizationCreateRequest,
    principal: CurrentPrincipal,
    db: Db,
) -> OrganizationDetail:
    org = service.create_organization(db, payload, principal.user)
    return service.organization_detail(db, org, principal.user.id)


@router.get("")
def list_organizations(
    db: Db,
    principal: OptionalPrincipal,
    q: Search = None,
    limit: Limit = 20,
    offset: Offset = 0,
    exclude_owned: bool = False,
) -> OrganizationPage:
    # An anonymous visitor owns nothing, so the flag changes nothing for them.
    excluded = principal.user.id if exclude_owned and principal else None
    page = service.list_organizations(db, q, limit, offset, excluded)
    pictures = org_post_pictures(db, {item.id for item in page.items})
    for item in page.items:
        item.post_pictures = pictures.get(item.id, [])
    return page


@router.get("/mine")
def list_my_organizations(principal: CurrentPrincipal, db: Db) -> list[MyOrganization]:
    return service.list_my_organizations(db, principal.user.id)


@router.get("/{slug}")
def get_organization(
    slug: Slug, db: Db, principal: OptionalPrincipal
) -> OrganizationDetail:
    org = service.load_organization(db, slug)
    return service.organization_detail(
        db, org, principal.user.id if principal else None
    )


@router.patch("/{slug}")
def update_organization(
    slug: Slug,
    payload: OrganizationUpdateRequest,
    principal: CurrentPrincipal,
    db: Db,
    client: Client,
) -> OrganizationDetail:
    user_id = principal.user.id
    org = service.load_organization(db, slug)
    require_permission(db, org, user_id, ORGANIZATION_UPDATE)
    verification.reset_if_identity_changes(db, org, payload, user_id, client.ip)
    service.update_organization(db, org, payload, user_id)
    signals.profile_changed(org.id)
    return service.organization_detail(db, org, user_id)


@router.post("/{slug}/verification-request")
def request_verification(
    slug: Slug, principal: CurrentPrincipal, db: Db, client: Client
) -> OrganizationDetail:
    user_id = principal.user.id
    org = service.load_organization(db, slug)
    require_permission(db, org, user_id, ORGANIZATION_UPDATE)
    verification.request_verification(db, org, user_id, client.ip)
    return service.organization_detail(db, org, user_id)


@router.delete("/{slug}/verification-request")
def withdraw_verification_request(
    slug: Slug, principal: CurrentPrincipal, db: Db, client: Client
) -> OrganizationDetail:
    user_id = principal.user.id
    org = service.load_organization(db, slug)
    require_permission(db, org, user_id, ORGANIZATION_UPDATE)
    verification.withdraw_verification_request(db, org, user_id, client.ip)
    return service.organization_detail(db, org, user_id)


@router.delete("/{slug}", status_code=status.HTTP_204_NO_CONTENT)
def delete_organization(slug: Slug, principal: CurrentPrincipal, db: Db) -> None:
    org = service.load_organization(db, slug)
    require_owner(org, principal.user.id)
    org_id = org.id
    deletion.soft_delete_organization(db, org)
    signals.profile_changed(org_id)
    signals.owned_changed(principal.user.id)


@router.get("/mine/deleted")
def list_deleted_organizations(
    principal: CurrentPrincipal, db: Db
) -> list[DeletedOrganization]:
    return deletion.list_deleted_organizations(db, principal.user.id)


@router.post("/mine/deleted/{org_id}/restore")
def restore_organization(
    org_id: Uuid7, principal: CurrentPrincipal, db: Db
) -> OrganizationDetail:
    org = deletion.restore_organization(db, principal.user.id, org_id)
    signals.owned_changed(principal.user.id)
    return service.organization_detail(db, org, principal.user.id)


@router.delete("/mine/deleted/{org_id}", status_code=status.HTTP_204_NO_CONTENT)
def purge_organization(org_id: Uuid7, principal: CurrentPrincipal, db: Db) -> None:
    purge.purge_organization(db, principal.user.id, org_id)
    signals.owned_changed(principal.user.id)


@router.post("/{slug}/join")
def join_organization(
    slug: Slug, payload: JoinRequest, principal: CurrentPrincipal, db: Db
) -> ViewerMembership:
    user_id = principal.user.id
    org = service.load_organization(db, slug)
    membership.join_organization(db, org, user_id, payload.message)
    return service.viewer_membership(db, org, user_id)


@router.delete("/{slug}/membership", status_code=status.HTTP_204_NO_CONTENT)
def leave_organization(slug: Slug, principal: CurrentPrincipal, db: Db) -> None:
    org = service.load_organization(db, slug)
    membership.leave_organization(db, org, principal.user.id)


@router.get("/{slug}/members")
def list_members(
    slug: Slug,
    principal: CurrentPrincipal,
    db: Db,
    limit: Limit = 50,
    offset: Offset = 0,
) -> MemberPage:
    org = service.load_organization(db, slug)
    require_member(db, org, principal.user.id)
    return membership.list_members(db, org, limit, offset)


@router.get("/{slug}/members/{user_id}")
def get_member(
    slug: Slug, user_id: Uuid7, principal: CurrentPrincipal, db: Db
) -> MemberDetail:
    """Contact details and work in this organization, for those who manage members."""
    org = service.load_organization(db, slug)
    member_profile.require_profile_reader(require_member(db, org, principal.user.id))
    return member_profile.member_detail(db, org, user_id)


@router.patch("/{slug}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def set_member_role(
    slug: Slug,
    user_id: Uuid7,
    payload: MemberRoleRequest,
    principal: CurrentPrincipal,
    db: Db,
) -> None:
    org = service.load_organization(db, slug)
    require_owner(org, principal.user.id)
    member_admin.set_member_role(
        db, org, principal.user.id, user_id, payload.role, payload.reason
    )


@router.delete("/{slug}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(
    slug: Slug,
    user_id: Uuid7,
    payload: MemberRemoveRequest,
    principal: CurrentPrincipal,
    db: Db,
) -> None:
    org = service.load_organization(db, slug)
    require_permission(db, org, principal.user.id, MEMBERS_REMOVE)
    member_admin.remove_member(db, org, principal.user.id, user_id, payload.reason)


@router.get("/{slug}/applications")
def list_applications(
    slug: Slug,
    principal: CurrentPrincipal,
    db: Db,
    limit: Limit = 50,
    offset: Offset = 0,
) -> ApplicationPage:
    org = service.load_organization(db, slug)
    require_permission(db, org, principal.user.id, APPLICATIONS_REVIEW)
    return membership.list_applications(db, org, limit, offset)


@router.post(
    "/{slug}/applications/{user_id}/approve",
    status_code=status.HTTP_204_NO_CONTENT,
)
def approve_application(
    slug: Slug, user_id: Uuid7, principal: CurrentPrincipal, db: Db
) -> None:
    org = service.load_organization(db, slug)
    require_permission(db, org, principal.user.id, APPLICATIONS_REVIEW)
    membership.approve_application(db, org, user_id)


@router.post(
    "/{slug}/applications/{user_id}/reject",
    status_code=status.HTTP_204_NO_CONTENT,
)
def reject_application(
    slug: Slug, user_id: Uuid7, principal: CurrentPrincipal, db: Db
) -> None:
    org = service.load_organization(db, slug)
    require_permission(db, org, principal.user.id, APPLICATIONS_REVIEW)
    membership.reject_application(db, org, user_id)
