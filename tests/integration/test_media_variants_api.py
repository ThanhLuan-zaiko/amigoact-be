"""GET /media/{asset_id}/file?w= serves resized pictures."""

import uuid
from collections.abc import Callable
from io import BytesIO
from pathlib import Path

from PIL import Image

from src.media import variants
from src.models.media import MediaAsset
from tests.activity_helpers import make_org, user
from tests.conftest import ApiContext
from tests.media_helpers import (
    GRACE_DAYS,
    MP4,
    age,
    clean,
    db_row,
    picture,
    unique_picture,
    uploaded,
)

Bearer = Callable[[str], dict[str, str]]


def size_of(content: bytes) -> tuple[int, int]:
    with Image.open(BytesIO(content)) as served:
        return served.size


def test_upload_reports_size_and_placeholder(
    api: ApiContext, bearer: Bearer, media_root: Path
) -> None:
    headers, _ = user(api, bearer, "sizes")

    body = uploaded(api, headers, picture("JPEG", 1200, 800))

    assert (body["width"], body["height"]) == (1200, 800)
    assert body["placeholder"].startswith("data:image/webp;base64,")
    row = db_row(MediaAsset, uuid.UUID(body["id"]))
    assert (row.width, row.height) == (1200, 800)
    assert variants.available_widths(media_root, row.asset_id) == [320, 640, 1080, 1200]


def test_w_picks_the_smallest_variant_that_covers_it(
    api: ApiContext, bearer: Bearer, media_root: Path
) -> None:
    headers, _ = user(api, bearer, "pick")
    url = uploaded(api, headers, picture("PNG", 1200, 600))["url"]

    small = api.client.get(f"{url}?w=300", headers=headers)
    middle = api.client.get(f"{url}?w=700", headers=headers)
    full = api.client.get(url, headers=headers)

    assert small.status_code == 200
    assert small.headers["content-type"] == "image/webp"
    assert size_of(small.content) == (320, 160)
    assert size_of(middle.content) == (1080, 540)
    assert size_of(full.content) == (1200, 600)


def test_public_variant_is_cached_for_good(
    api: ApiContext, bearer: Bearer, media_root: Path
) -> None:
    headers, _ = user(api, bearer, "cache")
    slug = make_org(api, headers)
    logo = uploaded(api, headers, picture("PNG", 64, 64))
    attached = api.client.put(
        f"/organizations/{slug}/logo", headers=headers, json={"asset_id": logo["id"]}
    )
    assert attached.status_code == 204, attached.text

    response = api.client.get(f"{logo['url']}?w=640")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "public, max-age=31536000, immutable"


def test_older_upload_gets_its_variants_on_first_read(
    api: ApiContext, bearer: Bearer, media_root: Path
) -> None:
    headers, _ = user(api, bearer, "older")
    body = uploaded(api, headers, picture("PNG", 500, 250))
    asset_id = uuid.UUID(body["id"])
    variants.remove_variants(media_root, asset_id)

    response = api.client.get(f"{body['url']}?w=320", headers=headers)

    assert response.status_code == 200
    assert size_of(response.content) == (320, 160)
    assert variants.available_widths(media_root, asset_id) == [320, 500]


def test_video_ignores_w_and_is_served_as_uploaded(
    api: ApiContext, bearer: Bearer, media_root: Path
) -> None:
    headers, _ = user(api, bearer, "video")
    data = MP4 + uuid.uuid4().bytes
    body = uploaded(api, headers, data)

    response = api.client.get(f"{body['url']}?w=320", headers=headers)

    assert response.status_code == 200
    assert response.content == data
    assert body["width"] is None


def test_cleanup_removes_the_variants_with_the_file(
    api: ApiContext, bearer: Bearer, media_root: Path
) -> None:
    headers, user_id = user(api, bearer, "sweep")
    body = uploaded(api, headers, unique_picture())
    age(body["id"], GRACE_DAYS + 1)

    clean(media_root, user_id, apply=True)

    assert not (media_root / f"{body['id']}.png").exists()
    assert not variants.variant_dir(media_root, uuid.UUID(body["id"])).exists()
