"""Regression tests: a failed action leaves the reports open, and reports keep the
owner of their content."""

from collections.abc import Callable

from sqlalchemy import select

from src.app import app
from src.models.platform import ContentReport
from tests.conftest import ApiContext
from tests.integration.test_platform_admin_api import create_org, register_admin
from tests.integration.test_report_actions_api import file, notices, person, resolve

Bearer = Callable[[str], dict[str, str]]


def test_a_refused_action_closes_nothing_and_tells_nobody(
    api: ApiContext, bearer: Bearer
) -> None:
    _, owner = person(api, bearer, "rowner")
    org = create_org(api, owner)
    _, reporter = person(api, bearer, "rreporter")
    report_id = file(api, reporter, "organization", org["id"])
    admin = register_admin(api, bearer)
    hidden = api.client.post(
        f"/platform/organizations/{org['id']}/hide",
        headers=admin,
        json={"reason": "An truoc khi xu ly"},
    )
    assert hidden.status_code == 200, hidden.text

    # The organization is already hidden, so the action fails after the reports
    # were updated in the session: everything rolls back together.
    response = resolve(
        api, admin, report_id, action="hide_organization", note="An to chuc nay"
    )
    assert (response.status_code, response.json()["detail"]) == (
        409,
        "organization_already_hidden",
    )
    with app.state.engine.connect() as connection:
        row = connection.execute(
            select(ContentReport.status, ContentReport.action).where(
                ContentReport.id == report_id
            )
        ).one()
    assert tuple(row) == ("open", None)
    assert notices(api, reporter) == []

    # Closing without an action still works for a decision taken elsewhere.
    closed = resolve(api, admin, report_id, note="Da an o trang to chuc")
    assert closed.status_code == 200, closed.text
    assert closed.json()["action"] is None


def test_a_new_report_records_whose_content_it_is(
    api: ApiContext, bearer: Bearer
) -> None:
    owner_id, owner = person(api, bearer, "wowner")
    org = create_org(api, owner)
    _, reporter = person(api, bearer, "wreporter")
    report_id = file(api, reporter, "organization", org["id"])
    with app.state.engine.connect() as connection:
        stored = connection.scalar(
            select(ContentReport.target_owner_id).where(ContentReport.id == report_id)
        )
    assert str(stored) == owner_id
