"""PUT /media/{asset_id}/focus and the focal point in responses."""

import uuid
from collections.abc import Callable
from pathlib import Path

from src.media import variants
from src.models.media import MediaAsset
from tests.activity_helpers import make_org, user
from tests.conftest import ApiContext
from tests.media_helpers import db_row, picture, uploaded

Bearer = Callable[[str], dict[str, str]]
FOCUS_PATH = "/media/{asset_id}/focus"


def focus_path(asset_id: str) -> str:
    return FOCUS_PATH.format(asset_id=asset_id)


def test_upload_reports_a_guessed_focus(
    api: ApiContext, bearer: Bearer, media_root: Path
) -> None:
    headers, _ = user(api, bearer, "guess")

    body = uploaded(api, headers, picture("PNG", 300, 200))

    assert 0 <= body["focus"]["x"] <= 1
    assert 0 <= body["focus"]["y"] <= 1
    row = db_row(MediaAsset, uuid.UUID(body["id"]))
    assert row.metadata_json["focus_source"] == "auto"


def test_uploader_moves_the_focus(
    api: ApiContext, bearer: Bearer, media_root: Path
) -> None:
    headers, _ = user(api, bearer, "mover")
    body = uploaded(api, headers, picture("PNG", 300, 200))

    response = api.client.put(
        focus_path(body["id"]), headers=headers, json={"x": 0.2, "y": 0.75}
    )

    assert response.status_code == 200, response.text
    assert response.json()["focus"] == {"x": 0.2, "y": 0.75}
    row = db_row(MediaAsset, uuid.UUID(body["id"]))
    assert row.metadata_json["focus"] == {"x": 0.2, "y": 0.75}
    assert row.metadata_json["focus_source"] == "user"
    assert row.metadata_json["placeholder"] == body["placeholder"]


def test_organization_reports_cover_and_logo_focus(
    api: ApiContext, bearer: Bearer, media_root: Path
) -> None:
    headers, _ = user(api, bearer, "orgfocus")
    slug = make_org(api, headers)
    cover = uploaded(api, headers, picture("PNG", 400, 200))
    api.client.put(focus_path(cover["id"]), headers=headers, json={"x": 0.1, "y": 0.9})
    attached = api.client.put(
        f"/organizations/{slug}/cover", headers=headers, json={"asset_id": cover["id"]}
    )
    assert attached.status_code == 204, attached.text

    detail = api.client.get(f"/organizations/{slug}").json()

    assert detail["cover_focus"] == {"x": 0.1, "y": 0.9}
    assert detail["logo_focus"] is None


def test_gallery_items_report_their_focus(
    api: ApiContext, bearer: Bearer, media_root: Path
) -> None:
    headers, _ = user(api, bearer, "galfocus")
    slug = make_org(api, headers)
    photo = uploaded(api, headers, picture("PNG", 120, 90))
    api.client.put(focus_path(photo["id"]), headers=headers, json={"x": 0.6, "y": 0.3})
    added = api.client.post(
        f"/organizations/{slug}/gallery",
        headers=headers,
        json={"asset_id": photo["id"]},
    )
    assert added.status_code in (200, 201), added.text

    items = api.client.get(f"/organizations/{slug}/gallery").json()

    assert items[0]["focus"] == {"x": 0.6, "y": 0.3}


def test_older_upload_gets_a_focus_on_first_read(
    api: ApiContext, bearer: Bearer, media_root: Path
) -> None:
    headers, _ = user(api, bearer, "olderfocus")
    body = uploaded(api, headers, picture("PNG", 500, 250))
    asset_id = uuid.UUID(body["id"])
    with_no_focus(asset_id)
    assert variants.available_widths(media_root, asset_id)

    assert api.client.get(body["url"], headers=headers).status_code == 200

    row = db_row(MediaAsset, asset_id)
    assert row.metadata_json["focus_source"] == "auto"


def with_no_focus(asset_id: uuid.UUID) -> None:
    from sqlalchemy import update

    from src.app import app

    with app.state.engine.begin() as connection:
        connection.execute(
            update(MediaAsset)
            .where(MediaAsset.asset_id == asset_id)
            .values(metadata_json={"placeholder": "data:x"})
        )
