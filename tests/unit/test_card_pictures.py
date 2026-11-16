from typing import Any, cast

from sqlalchemy.orm import Session

from src.activities.schemas import ActivitySummary
from src.media.focus import CardPicture, Focus
from src.organizations.schemas import OrganizationSummary
from src.posts.pictures import ORG_PICTURE_COUNT, activity_pictures, org_post_pictures

# Never touched: empty inputs return before any query.
NO_DB = cast(Session, None)


def test_empty_inputs_need_no_query() -> None:
    assert org_post_pictures(NO_DB, set()) == {}
    assert activity_pictures(NO_DB, {}) == {}


def test_org_cards_show_a_short_strip() -> None:
    assert 1 <= ORG_PICTURE_COUNT <= 4


def test_card_picture_focus_is_optional() -> None:
    assert CardPicture(url="/media/x/file").focus is None
    picture = CardPicture(url="/media/x/file", focus=Focus(x=0.5, y=0.25))
    assert picture.model_dump() == {
        "url": "/media/x/file",
        "focus": {"x": 0.5, "y": 0.25},
    }


def test_summaries_default_to_no_pictures() -> None:
    fields: dict[str, Any] = {
        "id": "01a1cef5-c358-73e2-9970-e6018d79308c",
        "title": "T",
        "status": "published",
        "start_at": None,
        "end_at": None,
        "registration_deadline": None,
        "location": None,
        "city": None,
        "is_remote": False,
        "hours_awarded": None,
        "requires_approval": False,
        "capacity": None,
        "seats_taken": 0,
        "organization_name": "O",
        "organization_slug": "o",
    }
    assert ActivitySummary.model_validate(fields).picture is None
    org = OrganizationSummary.model_validate(
        {
            "id": "01a1cef5-c358-73e2-9970-e6018d79308c",
            "name": "O",
            "slug": "o",
            "description": None,
            "org_type": "club",
            "join_policy": "open",
            "member_count": 1,
            "created_at": "2026-11-16T00:00:00Z",
            "logo_url": None,
            "cover_url": None,
        }
    )
    assert org.post_pictures == []


def test_post_activity_summaries_need_no_query_when_empty() -> None:
    from src.posts.activity_link import activity_summaries

    assert activity_summaries(NO_DB, set()) == {}
