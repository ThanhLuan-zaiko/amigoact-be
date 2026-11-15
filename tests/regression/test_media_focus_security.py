"""Guards for PUT /media/{asset_id}/focus: only the uploader, only pictures, valid points."""

import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from src.models.media import MediaAsset
from tests.activity_helpers import user
from tests.conftest import ApiContext
from tests.media_helpers import MP4, db_row, picture, uploaded

Bearer = Callable[[str], dict[str, str]]


def focus_path(asset_id: str) -> str:
    return f"/media/{asset_id}/focus"


def test_someone_else_cannot_move_the_focus(
    api: ApiContext, bearer: Bearer, media_root: Path
) -> None:
    owner, _ = user(api, bearer, "focusowner")
    stranger, _ = user(api, bearer, "focusstranger")
    body = uploaded(api, owner, picture("PNG", 50, 40))
    before = db_row(MediaAsset, uuid.UUID(body["id"])).metadata_json

    response = api.client.put(
        focus_path(body["id"]), headers=stranger, json={"x": 0, "y": 0}
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "media_not_found"
    assert db_row(MediaAsset, uuid.UUID(body["id"])).metadata_json == before


def test_anonymous_cannot_move_the_focus(
    api: ApiContext, bearer: Bearer, media_root: Path
) -> None:
    owner, _ = user(api, bearer, "focusanon")
    body = uploaded(api, owner)

    response = api.client.put(
        focus_path(body["id"]),
        headers={k: v for k, v in owner.items() if k.lower() != "authorization"},
        json={"x": 0.5, "y": 0.5},
    )

    assert response.status_code == 401


def test_video_has_no_focus(api: ApiContext, bearer: Bearer, media_root: Path) -> None:
    owner, _ = user(api, bearer, "focusvideo")
    body = uploaded(api, owner, MP4 + uuid.uuid4().bytes)

    response = api.client.put(
        focus_path(body["id"]), headers=owner, json={"x": 0.5, "y": 0.5}
    )

    assert response.status_code == 415
    assert body["focus"] is None


@pytest.mark.parametrize(
    "payload",
    [
        {"x": 2, "y": 0.5},
        {"x": 0.5, "y": -1},
        {"x": "0.5", "y": 0.5},
        {"x": 0.5},
        {"x": 0.5, "y": 0.5, "focus_source": "auto"},
    ],
)
def test_bad_points_are_refused(
    api: ApiContext, bearer: Bearer, media_root: Path, payload: dict[str, Any]
) -> None:
    owner, _ = user(api, bearer, "focusbad")
    body = uploaded(api, owner)

    response = api.client.put(focus_path(body["id"]), headers=owner, json=payload)

    assert response.status_code == 422


def test_reading_the_file_keeps_a_point_the_uploader_set(
    api: ApiContext, bearer: Bearer, media_root: Path
) -> None:
    owner, _ = user(api, bearer, "focuskeep")
    body = uploaded(api, owner, picture("PNG", 300, 200))
    api.client.put(focus_path(body["id"]), headers=owner, json={"x": 0.9, "y": 0.1})

    api.client.get(f"{body['url']}?w=320", headers=owner)

    row = db_row(MediaAsset, uuid.UUID(body["id"]))
    assert row.metadata_json["focus"] == {"x": 0.9, "y": 0.1}
    assert row.metadata_json["focus_source"] == "user"
