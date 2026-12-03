"""What each route that changes data sends live. tests/unit/test_realtime_coverage.py
fails when a POST, PUT, PATCH, or DELETE route is missing here, so a new route
has to say whether open pages learn about it.

Each value starts with one of:
- "emits:"   the events it sends and on which topics
- "none:"    why nobody else needs to know at once
- "pending:" the rollout step that will add it (see docs/realtime.md)
"""

ACCOUNT = "none: only the person's own pages show it, and they reload on save"
AUTH = "none: sign-in state lives in cookies; sockets end with their ticket"
TICKET = "none: issues a socket ticket"
ACTIVITY = (
    "emits: activity.changed on activity:<id>, activities.changed on org:<id>"
    " (after the commit)"
)
ACTIVITY_COMPLETE = (
    "emits: activity.changed on activity:<id>, activities.changed on org:<id>,"
    " hours.changed on org-managers:<id> and each awarded volunteer's user topic"
    " (after the commit)"
)
REGISTRATION = (
    "emits: activity.changed on activity:<id>, activities.changed on org:<id>,"
    " registrations.changed on the registrant's user topic (after the commit)"
)
POST_CHANGE = (
    "emits: post.changed on post:<id>, posts.changed on org:<id> (after the commit)"
)
POST_LIST = "emits: posts.changed on org:<id> (after the commit)"
COMMENTS = "emits: comments.changed on post:<id> (after the commit)"
ATTENDANCE = (
    "emits: attendance.changed on activity:<id>, registrations.changed on the"
    " volunteer's user topic (after the commit)"
)
ATTENDANCE_HOURS = (
    "emits: attendance.changed on activity:<id>, registrations.changed and"
    " hours.changed on the volunteer's user topic, hours.changed on"
    " org-managers:<id> (after the commit)"
)
HOURS = (
    "emits: hours.changed on org-managers:<id> and the person's user topic"
    " (after the commit)"
)
ORG_PROFILE = "emits: organization.changed on org:<id> (after the commit)"
ORG_DELETE = (
    "emits: organization.changed on org:<id>, organizations.changed on the"
    " owner's user topic (after the commit)"
)
OWNED = "emits: organizations.changed on the owner's user topic (after the commit)"
CERTIFICATES = (
    "emits: certificates.changed on org-managers:<id>, activity:<id>, and the"
    " recipient's user topic (after the commit)"
)
TEMPLATES = "emits: certificates.changed on org-managers:<id> (after the commit)"
VERIFICATION = "emits: platform.changed on platform:<nil uuid> (the review queue)"
PLATFORM = (
    "emits: notification.created on the owner user topic, platform.changed on"
    " platform:<nil uuid>; suspend and hide send organization.suspended or"
    " organization.hidden with the reason on each member's and the owner's user"
    " topic; suspension then revokes org topics"
)
PLATFORM_ADMINS = (
    "emits: platform.changed on platform:<nil uuid>; a revoke sends"
    " platform.revoked with the reason on the person's user topic, then revokes"
    " that topic from them"
)
PLATFORM_TEAM = "emits: platform.changed on platform:<nil uuid>"
PLATFORM_USERS = (
    "emits: platform.changed on platform:<nil uuid>; a lock sends account.suspended"
    " with the reason on the account's user topic, then revokes its user, org,"
    " and room topics"
)
POST_GONE = (
    "emits: post.hidden or post.deleted with the reason on post:<id>, to everyone"
    " but the moderator, and posts.changed on org:<id>; an author deleting"
    " their own post sends only posts.changed"
)
MESSAGE = "emits: message.created/updated/deleted on room:<id>"
NOTIFY_READ = "emits: notification.read/read_all on user:<id>"
ROOMS = "emits: rooms.changed on org:<id>, or user:<id> for the people it adds"
JOIN = (
    "emits: applications.changed on org-managers:<id> or members.changed on"
    " org:<id>, membership.changed on user:<id>, notification.created"
)
DECIDE = (
    "emits: applications.changed on org-managers:<id>, members.changed on"
    " org:<id> when approved, membership.changed and notification.created on user:<id>"
)
LEAVE = (
    "emits: members.changed or applications.changed, membership.changed,"
    " notification.created/deleted; revokes the person's org and room topics"
)
REMOVE = (
    "emits: organization.removed with the reason, members.changed,"
    " membership.changed, notification.created; revokes the person's org and"
    " room topics"
)
ROLES = (
    "emits: roles.changed and members.changed on org:<id>, membership.changed on"
    " user:<id> for each holder; a holder who is no longer staff loses org-managers:<id>"
)
ROLE = (
    "emits: members.changed on org:<id>, membership.changed on user:<id>;"
    " a demotion sends organization.demoted with the reason on user:<id>, then"
    " revokes org-managers:<id> and restricted rooms"
)

ROUTES: dict[tuple[str, str], str] = {
    ("PATCH", "/account/me"): ACCOUNT,
    ("PUT", "/account/me/avatar"): ACCOUNT,
    ("POST", "/auth/email/resend"): AUTH,
    ("POST", "/auth/email/verify"): AUTH,
    ("POST", "/auth/login"): AUTH,
    ("POST", "/auth/logout"): AUTH,
    ("POST", "/auth/logout-all"): AUTH,
    ("POST", "/auth/password/change"): AUTH,
    ("POST", "/auth/password/forgot"): AUTH,
    ("POST", "/auth/password/reset"): AUTH,
    ("POST", "/auth/refresh"): AUTH,
    ("POST", "/auth/register"): AUTH,
    ("DELETE", "/auth/sessions/{session_id}"): AUTH,
    ("POST", "/chat/tickets"): TICKET,
    ("POST", "/realtime/tickets"): TICKET,
    ("POST", "/media"): "none: an upload is private until something uses it",
    ("PUT", "/media/{asset_id}/focus"): "none: changes only how crops are drawn",
    ("PUT", "/notifications/preferences"): "none: affects only future notifications",
    ("POST", "/notifications/read-all"): NOTIFY_READ,
    ("POST", "/notifications/{notification_id}/read"): NOTIFY_READ,
    # Chat
    ("POST", "/rooms/{room_id}/messages"): MESSAGE,
    ("PATCH", "/messages/{message_id}"): MESSAGE,
    ("DELETE", "/messages/{message_id}"): MESSAGE,
    ("POST", "/messages/{message_id}/reactions"): MESSAGE,
    ("DELETE", "/messages/{message_id}/reactions/{emoji}"): MESSAGE,
    ("POST", "/rooms/{room_id}/pins/{message_id}"): MESSAGE,
    ("DELETE", "/rooms/{room_id}/pins/{message_id}"): MESSAGE,
    ("POST", "/rooms/{room_id}/read"): "none: the reader's own position",
    ("POST", "/organizations/{slug}/chat/channels"): ROOMS,
    ("POST", "/chat/channels/{channel_id}/archive"): ROOMS,
    ("POST", "/chat/channels/{channel_id}/members"): ROOMS,
    ("DELETE", "/chat/channels/{channel_id}/members/{user_id}"): (
        "emits: revokes room:<id> for the removed person"
    ),
    ("POST", "/organizations/{slug}/chat/dms"): ROOMS,
    # Membership
    ("POST", "/organizations/{slug}/join"): JOIN,
    ("DELETE", "/organizations/{slug}/membership"): LEAVE,
    ("POST", "/organizations/{slug}/applications/{user_id}/approve"): DECIDE,
    ("POST", "/organizations/{slug}/applications/{user_id}/reject"): DECIDE,
    ("PATCH", "/organizations/{slug}/members/{user_id}"): ROLE,
    ("PUT", "/organizations/{slug}/members/{user_id}/roles"): ROLE,
    ("POST", "/organizations/{slug}/roles"): ROLES,
    ("PUT", "/organizations/{slug}/roles/order"): ROLES,
    ("PATCH", "/organizations/{slug}/roles/{role_id}"): ROLES,
    ("DELETE", "/organizations/{slug}/roles/{role_id}"): ROLES,
    ("DELETE", "/organizations/{slug}/members/{user_id}"): REMOVE,
    ("POST", "/organizations"): "none: a new organization has nobody watching yet",
    # Later phases
    ("PATCH", "/organizations/{slug}"): ORG_PROFILE,
    ("DELETE", "/organizations/{slug}"): ORG_DELETE,
    ("POST", "/organizations/{slug}/verification-request"): VERIFICATION,
    ("DELETE", "/organizations/{slug}/verification-request"): VERIFICATION,
    ("DELETE", "/organizations/mine/deleted/{org_id}"): OWNED,
    ("POST", "/organizations/mine/deleted/{org_id}/restore"): OWNED,
    ("PUT", "/organizations/{slug}/cover"): ORG_PROFILE,
    ("PUT", "/organizations/{slug}/logo"): ORG_PROFILE,
    ("PUT", "/organizations/{slug}/pictures"): ORG_PROFILE,
    ("POST", "/organizations/{slug}/gallery"): ORG_PROFILE,
    ("DELETE", "/organizations/{slug}/gallery/{asset_id}"): ORG_PROFILE,
    ("PUT", "/organizations/{slug}/hour-rule"): HOURS,
    ("POST", "/organizations/{slug}/certificate-templates"): TEMPLATES,
    ("PATCH", "/certificate-templates/{template_id}"): TEMPLATES,
    ("POST", "/certificates/{certificate_id}/reinstate"): CERTIFICATES,
    ("POST", "/certificates/{certificate_id}/revoke"): CERTIFICATES,
    ("POST", "/activities/{activity_id}/certificates"): CERTIFICATES,
    ("POST", "/activities/{activity_id}/hour-adjustments"): HOURS,
    ("POST", "/organizations/{slug}/activities"): ACTIVITY,
    ("PATCH", "/activities/{activity_id}"): ACTIVITY,
    ("DELETE", "/activities/{activity_id}"): ACTIVITY,
    ("POST", "/activities/{activity_id}/cancel"): ACTIVITY_COMPLETE,
    ("POST", "/activities/{activity_id}/complete"): ACTIVITY_COMPLETE,
    ("PUT", "/activities/{activity_id}/cover"): ACTIVITY,
    ("POST", "/activities/{activity_id}/publish"): ACTIVITY,
    ("DELETE", "/activities/{activity_id}/purge"): ACTIVITY,
    ("POST", "/activities/{activity_id}/restore"): ACTIVITY,
    ("POST", "/activities/{activity_id}/registrations"): REGISTRATION,
    ("POST", "/activities/{activity_id}/shifts"): ACTIVITY,
    ("PUT", "/activities/{activity_id}/shifts/{shift_id}"): ACTIVITY,
    ("DELETE", "/activities/{activity_id}/shifts/{shift_id}"): ACTIVITY,
    ("DELETE", "/registrations/{registration_id}"): REGISTRATION,
    ("POST", "/registrations/{registration_id}/approve"): REGISTRATION,
    ("POST", "/registrations/{registration_id}/reject"): REGISTRATION,
    ("POST", "/activities/{activity_id}/attendance-sessions"): ATTENDANCE,
    ("POST", "/attendance-sessions/{session_id}/close"): ATTENDANCE,
    ("POST", "/attendance-sessions/{session_id}/records"): ATTENDANCE,
    ("POST", "/attendance/check-in"): ATTENDANCE,
    ("DELETE", "/attendance-records/{record_id}"): ATTENDANCE_HOURS,
    ("POST", "/attendance-records/{record_id}/verify"): ATTENDANCE_HOURS,
    ("POST", "/registrations/{registration_id}/appeals"): ATTENDANCE,
    ("POST", "/appeals/{appeal_id}/approve"): ATTENDANCE_HOURS,
    ("POST", "/appeals/{appeal_id}/reject"): ATTENDANCE,
    ("POST", "/organizations/{slug}/posts"): POST_CHANGE,
    ("PATCH", "/posts/{post_id}"): POST_CHANGE,
    ("DELETE", "/posts/{post_id}"): POST_GONE,
    ("POST", "/posts/{post_id}/comments"): COMMENTS,
    ("POST", "/posts/{post_id}/hide"): POST_GONE,
    ("POST", "/posts/{post_id}/unhide"): POST_CHANGE,
    ("POST", "/posts/{post_id}/pin"): POST_CHANGE,
    ("POST", "/posts/{post_id}/unpin"): POST_CHANGE,
    ("POST", "/posts/{post_id}/publish"): POST_CHANGE,
    ("DELETE", "/posts/{post_id}/purge"): POST_LIST,
    ("POST", "/posts/{post_id}/restore"): POST_CHANGE,
    ("PATCH", "/comments/{comment_id}"): COMMENTS,
    ("DELETE", "/comments/{comment_id}"): COMMENTS,
    ("POST", "/comments/{comment_id}/restore"): COMMENTS,
    ("PUT", "/comments/{comment_id}/like"): COMMENTS,
    ("DELETE", "/comments/{comment_id}/like"): COMMENTS,
    ("PATCH", "/platform/organizations/{org_id}/verification"): PLATFORM,
    ("POST", "/platform/organizations/bulk"): PLATFORM,
    ("POST", "/platform/organizations/{org_id}/suspend"): PLATFORM,
    ("POST", "/platform/organizations/{org_id}/unsuspend"): PLATFORM,
    ("POST", "/platform/organizations/{org_id}/hide"): PLATFORM,
    ("POST", "/platform/organizations/{org_id}/unhide"): PLATFORM,
    ("POST", "/platform/admins"): PLATFORM_ADMINS,
    ("PATCH", "/platform/admins/{user_id}"): PLATFORM_ADMINS,
    ("DELETE", "/platform/admins/{user_id}"): PLATFORM_ADMINS,
    ("POST", "/platform/users/{user_id}/suspend"): PLATFORM_USERS,
    ("POST", "/platform/users/{user_id}/unsuspend"): PLATFORM_TEAM,
    ("POST", "/platform/reports/{report_id}/resolve"): PLATFORM_TEAM,
    ("POST", "/platform/reports/{report_id}/dismiss"): PLATFORM_TEAM,
    ("POST", "/reports"): PLATFORM_TEAM,
}
