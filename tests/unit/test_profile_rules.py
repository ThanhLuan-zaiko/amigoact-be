"""Visibility and cleaning rules of the public volunteer profile. No database."""

import uuid

import pytest
from pydantic import ValidationError

from src.auth.schemas import ProfileUpdateRequest, clean_interests
from src.models.auth import User
from src.profiles.service import details_visible


def user_with(visibility: str) -> User:
    user = User()
    user.id = uuid.uuid7()
    user.profile_visibility = visibility
    return user


def test_public_profile_is_visible_to_everyone() -> None:
    user = user_with("public")
    assert details_visible(user, uuid.uuid7()) is True


def test_private_profile_is_hidden_from_strangers() -> None:
    user = user_with("private")
    assert details_visible(user, uuid.uuid7()) is False


def test_private_profile_is_visible_to_the_owner() -> None:
    user = user_with("private")
    assert details_visible(user, user.id) is True


def test_interests_lose_duplicates_regardless_of_case() -> None:
    assert clean_interests(["So cuu", "so cuu", "SO CUU", "Chup anh"]) == [
        "So cuu",
        "Chup anh",
    ]


def test_interests_keep_their_order() -> None:
    assert clean_interests(["b", "a", "b"]) == ["b", "a"]


def test_update_rejects_null_interests() -> None:
    with pytest.raises(ValidationError):
        ProfileUpdateRequest.model_validate({"interests": None})


def test_update_rejects_null_visibility() -> None:
    with pytest.raises(ValidationError):
        ProfileUpdateRequest.model_validate({"profile_visibility": None})


def test_update_rejects_unknown_visibility() -> None:
    with pytest.raises(ValidationError):
        ProfileUpdateRequest.model_validate({"profile_visibility": "friends"})


def test_update_accepts_a_full_privacy_payload() -> None:
    payload = ProfileUpdateRequest.model_validate(
        {
            "bio": "Dong hanh cung cong dong.\nNam thu ba.",
            "interests": ["so cuu", "day tre em"],
            "profile_visibility": "private",
        }
    )
    assert payload.bio is not None and "\n" in payload.bio
    assert payload.interests == ["so cuu", "day tre em"]
    assert payload.profile_visibility == "private"


def test_bio_normalizes_line_breaks() -> None:
    payload = ProfileUpdateRequest.model_validate({"bio": "mot\r\nhai\rba"})
    assert payload.bio == "mot\nhai\nba"


def test_update_rejects_null_email_visible() -> None:
    with pytest.raises(ValidationError):
        ProfileUpdateRequest.model_validate({"email_visible": None})


def test_update_rejects_string_email_visible() -> None:
    with pytest.raises(ValidationError):
        ProfileUpdateRequest.model_validate({"email_visible": "true"})


def test_update_accepts_boolean_email_visible() -> None:
    request = ProfileUpdateRequest.model_validate({"email_visible": True})
    assert request.email_visible is True
