"""Unit tests for the rules of resolving a report with an action."""

import uuid
from typing import Any

import pytest
from fastapi import HTTPException

from src.notifications.delivery import SUBJECTS
from src.notifications.events import NOTIFICATION_TYPES
from src.platform_admin.permissions import (
    ORGANIZATIONS_HIDE,
    ORGANIZATIONS_SUSPEND,
    REPORTS_MANAGE,
    USERS_SUSPEND,
)
from src.platform_admin.report_actions import (
    ACTIONS,
    action_problem,
    check_action,
    required_permission,
)
from src.platform_admin.report_notices import unique_reporters
from src.platform_admin.report_schemas import ReportResolveRequest


def test_closing_only_needs_no_reason() -> None:
    assert action_problem("none", "organization", None) == {}
    assert action_problem("none", "comment", "ok") == {}


@pytest.mark.parametrize(
    ("action", "target"),
    [
        ("hide_organization", "organization"),
        ("suspend_organization", "organization"),
        ("hide_post", "post"),
        ("delete_comment", "comment"),
        ("suspend_user", "user"),
    ],
)
def test_each_action_fits_one_kind_of_target(action: str, target: str) -> None:
    assert action_problem(action, target, "Ly do du dai") == {}
    for other in {"organization", "post", "comment", "user"} - {target}:
        assert action_problem(action, other, "Ly do du dai") == {
            "action": "report_action_invalid"
        }


def test_an_action_needs_a_reason_of_five_characters() -> None:
    assert action_problem("hide_post", "post", None) == {"note": "missing"}
    assert action_problem("hide_post", "post", "abcd") == {"note": "string_too_short"}
    assert action_problem("hide_post", "post", "abcde") == {}


def test_check_action_raises_a_validation_failure() -> None:
    with pytest.raises(HTTPException) as caught:
        check_action("suspend_user", "post", "Ly do du dai")
    assert caught.value.status_code == 422
    detail: Any = caught.value.detail
    assert detail[0]["type"] == "report_action_invalid"


def test_each_action_needs_the_permission_of_its_page() -> None:
    assert required_permission("hide_organization") == ORGANIZATIONS_HIDE
    assert required_permission("suspend_organization") == ORGANIZATIONS_SUSPEND
    assert required_permission("suspend_user") == USERS_SUSPEND
    assert required_permission("hide_post") == REPORTS_MANAGE
    assert required_permission("delete_comment") == REPORTS_MANAGE
    assert required_permission("none") == REPORTS_MANAGE


def test_the_request_accepts_exactly_the_known_actions() -> None:
    assert ReportResolveRequest().action == "none"
    for action in ACTIONS:
        assert ReportResolveRequest(action=action, note="Ly do").action == action
    with pytest.raises(ValueError):
        ReportResolveRequest.model_validate({"action": "ban_forever"})
    with pytest.raises(ValueError):
        ReportResolveRequest.model_validate({"note": "x", "extra": 1})


def test_each_reporter_is_told_once() -> None:
    a, b = uuid.uuid7(), uuid.uuid7()
    assert unique_reporters([a, None, b, a]) == [a, b]
    assert unique_reporters([None]) == []


def test_report_notices_have_an_email_subject() -> None:
    assert "report_handled" in NOTIFICATION_TYPES
    assert SUBJECTS["report_handled"] == "Your report was reviewed"
