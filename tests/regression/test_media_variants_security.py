"""Guards for picture variants: no EXIF leaks, broken files are refused, bad widths fail."""

from collections.abc import Callable
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from tests.activity_helpers import user
from tests.conftest import ApiContext
from tests.media_helpers import BROKEN_PNG, upload, uploaded

Bearer = Callable[[str], dict[str, str]]
GPS_TAG = 0x8825


def jpeg_with_gps() -> bytes:
    exif = Image.Exif()
    exif[GPS_TAG] = {1: "N", 2: (10.0, 46.0, 0.0)}
    buffer = BytesIO()
    Image.new("RGB", (40, 30), (10, 10, 10)).save(buffer, "JPEG", exif=exif.tobytes())
    return buffer.getvalue()


def test_served_picture_never_carries_gps(
    api: ApiContext, bearer: Bearer, media_root: Path
) -> None:
    headers, _ = user(api, bearer, "gps")
    data = jpeg_with_gps()
    url = uploaded(api, headers, data)["url"]

    for query in ("", "?w=320"):
        response = api.client.get(f"{url}{query}", headers=headers)
        assert response.status_code == 200
        assert response.content != data
        with Image.open(BytesIO(response.content)) as served:
            assert not served.getexif()


def test_picture_that_cannot_be_decoded_is_refused_and_not_stored(
    api: ApiContext, bearer: Bearer, media_root: Path
) -> None:
    headers, _ = user(api, bearer, "broken")

    response = upload(api, headers, BROKEN_PNG)

    assert response.status_code == 415
    assert response.json()["detail"] == "unsupported_media_type"
    assert not any(path.name.endswith(".png") for path in media_root.rglob("*"))


@pytest.mark.parametrize("width", ["0", "-5", "abc", "4097"])
def test_out_of_range_width_is_a_validation_error(
    api: ApiContext, bearer: Bearer, media_root: Path, width: str
) -> None:
    headers, _ = user(api, bearer, "width")
    url = uploaded(api, headers)["url"]

    response = api.client.get(f"{url}?w={width}", headers=headers)

    assert response.status_code == 422


def test_private_picture_variant_stays_private(
    api: ApiContext, bearer: Bearer, media_root: Path
) -> None:
    owner, _ = user(api, bearer, "owner")
    stranger, _ = user(api, bearer, "stranger")
    url = uploaded(api, owner)["url"]

    response = api.client.get(f"{url}?w=320", headers=stranger)

    assert response.status_code == 404
