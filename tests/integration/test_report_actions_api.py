"""Integration tests for resolving a report together with an action on the
content, telling the reporters, and the owner's earlier violations."""

from collections.abc import Callable
from typing import Any

from sqlalchemy import select

from src.app import app
from src.models.auth import User
from src.models.organizations import Organization
from src.models.platform import ContentReport
from src.models.posts import OrgPost, PostComment
from tests.conftest import ApiContext
from tests.integration.test_platform_admin_api import create_org, register_admin
from tests.integration.test_platform_admin_workflow import grant_role
from tests.post_helpers import comment, created, join, open_org

Bearer = Callable[[str], dict[str, str]]


def file(api: ApiContext, headers: dict[str, str], kind: str, target: str) -> str:
    response = api.client.post(
        "/reports",
        headers=headers,
        json={"target_type": kind, "target_id": target, "reason": "spam"},
    )
    assert response.status_code == 201, response.text
    report_id: str = response.json()["id"]
    return report_id


def resolve(
    api: ApiContext, headers: dict[str, str], report_id: str, **body: Any
) -> Any:
    return api.client.post(
        f"/platform/reports/{report_id}/resolve", headers=headers, json=body
    )


def notices(api: ApiContext, headers: dict[str, str]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = api.client.get(
        "/notifications", headers=headers
    ).json()["items"]
    return [item for item in items if item["type"] == "report_handled"]


def person(api: ApiContext, bearer: Bearer, name: str) -> tuple[str, dict[str, str]]:
    body = api.register(name)
    return body["user"]["id"], bearer(body["tokens"]["access_token"])


def test_hiding_a_reported_post_closes_reports_and_tells_reporters(
    api: ApiContext, bearer: Bearer
) -> None:
    owner_id, owner = person(api, bearer, "author")
    slug = open_org(api, owner)
    post = created(api, owner, slug, visibility="public")
    _, first = person(api, bearer, "first")
    _, second = person(api, bearer, "second")
    report_id = file(api, first, "post", post["id"])
    file(api, second, "post", post["id"])
    admin = register_admin(api, bearer)

    queue = api.client.get(
        "/platform/reports", headers=admin, params={"target_type": "post"}
    ).json()["items"]
    row = next(item for item in queue if item["id"] == report_id)
    assert row["target_owner_id"] == owner_id
    assert row["target_owner_name"] == "Test User"
    assert row["owner_violations"] == 0
    assert row["action"] is None

    response = resolve(api, admin, report_id, action="hide_post", note="Spam lap lai")
    assert response.status_code == 200, response.text
    assert response.json() == {"closed": 2, "action": "hide_post", "notified": 2}

    with app.state.engine.connect() as connection:
        hidden = connection.scalar(
            select(OrgPost.hidden_at).where(OrgPost.post_id == post["id"])
        )
        actions = connection.scalars(
            select(ContentReport.action).where(ContentReport.target_id == post["id"])
        ).all()
    assert hidden is not None
    assert actions == ["hide_post", "hide_post"]

    for reporter in (first, second):
        [notice] = notices(api, reporter)
        assert notice["data"]["outcome"] == "resolved"
        assert notice["data"]["target_type"] == "post"
        assert notice["data"]["target_label"] == post["title"]
        # The moderator's note concerns the author only.
        assert "Spam" not in str(notice["data"])

    handled = api.client.get(
        "/platform/reports",
        headers=admin,
        params={"state": "resolved", "target_type": "post"},
    ).json()["items"]
    row = next(item for item in handled if item["id"] == report_id)
    assert row["action"] == "hide_post"
    # One content found in breach, however many reports it had.
    assert row["owner_violations"] == 1


def test_deleting_a_comment_and_dismissing_tell_the_outcome(
    api: ApiContext, bearer: Bearer
) -> None:
    _, owner = person(api, bearer, "cowner")
    slug = open_org(api, owner)
    post = created(api, owner, slug, visibility="public")
    _, writer = person(api, bearer, "writer")
    join(api, slug, writer)
    said = comment(api, writer, post["id"], "Mua hang gia re tai day")
    assert said.status_code == 201, said.text
    comment_id = said.json()["id"]
    _, reporter = person(api, bearer, "creporter")
    report_id = file(api, reporter, "comment", comment_id)
    admin = register_admin(api, bearer)

    response = resolve(
        api, admin, report_id, action="delete_comment", note="Quang cao rac"
    )
    assert response.status_code == 200, response.text
    with app.state.engine.connect() as connection:
        deleted = connection.scalar(
            select(PostComment.deleted_at).where(PostComment.comment_id == comment_id)
        )
    assert deleted is not None

    org_report = file(api, reporter, "organization", _org_id(slug))
    dismissed = api.client.post(
        f"/platform/reports/{org_report}/dismiss", headers=admin, json={}
    )
    assert dismissed.status_code == 200, dismissed.text
    assert dismissed.json()["action"] is None
    outcomes = sorted(n["data"]["outcome"] for n in notices(api, reporter))
    assert outcomes == ["dismissed", "resolved"]


def _org_id(slug: str) -> str:
    with app.state.engine.connect() as connection:
        org_id = connection.scalar(
            select(Organization.id).where(Organization.slug == slug)
        )
    return str(org_id)


def test_organization_and_account_actions_reuse_moderation(
    api: ApiContext, bearer: Bearer
) -> None:
    owner_id, owner = person(api, bearer, "oowner")
    org = create_org(api, owner)
    _, reporter = person(api, bearer, "oreporter")
    admin = register_admin(api, bearer)

    org_report = file(api, reporter, "organization", org["id"])
    response = resolve(
        api, admin, org_report, action="suspend_organization", note="Lua dao gay quy"
    )
    assert response.status_code == 200, response.text
    with app.state.engine.connect() as connection:
        state = connection.scalar(
            select(Organization.status).where(Organization.id == org["id"])
        )
    assert state == "suspended"

    user_report = file(api, reporter, "user", owner_id)
    response = resolve(
        api, admin, user_report, action="suspend_user", note="Tai khoan lua dao"
    )
    assert response.status_code == 200, response.text
    with app.state.engine.connect() as connection:
        account = connection.scalar(select(User.status).where(User.id == owner_id))
    assert account == "suspended"


def test_actions_need_a_matching_target_a_reason_and_permission(
    api: ApiContext, bearer: Bearer
) -> None:
    owner_id, owner = person(api, bearer, "vowner")
    org = create_org(api, owner)
    _, reporter = person(api, bearer, "vreporter")
    org_report = file(api, reporter, "organization", org["id"])
    user_report = file(api, reporter, "user", owner_id)
    admin = register_admin(api, bearer)

    wrong = resolve(api, admin, org_report, action="hide_post", note="Khong khop")
    assert wrong.status_code == 422
    assert wrong.json()["detail"][0]["type"] == "report_action_invalid"
    short = resolve(api, admin, org_report, action="hide_organization", note="ab")
    assert short.json()["detail"][0]["type"] == "string_too_short"
    missing = resolve(api, admin, org_report, action="hide_organization")
    assert missing.json()["detail"][0]["type"] == "missing"
    unknown = resolve(api, admin, org_report, action="ban_forever", note="Khong co")
    assert unknown.status_code == 422

    moderator_id, moderator = person(api, bearer, "vmoderator")
    grant_role(moderator_id, "platform_moderator")
    # Moderators work reports but do not lock accounts.
    denied = resolve(api, moderator, user_report, action="suspend_user", note="Lua dao")
    assert (denied.status_code, denied.json()["detail"]) == (403, "platform_forbidden")

    with app.state.engine.connect() as connection:
        states = connection.scalars(
            select(ContentReport.status).where(
                ContentReport.id.in_([org_report, user_report])
            )
        ).all()
        account = connection.scalar(select(User.status).where(User.id == owner_id))
    # Nothing changed by the refused requests.
    assert sorted(states) == ["open", "open"]
    assert account == "active"
    assert notices(api, reporter) == []
