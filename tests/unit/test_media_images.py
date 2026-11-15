"""Picture processing and variant choice. No database, no network."""

import uuid
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from src.media import images, variants
from tests.media_helpers import BROKEN_PNG

GPS_TAG = 0x8825
ORIENTATION_TAG = 0x0112
ROTATE_90_CW = 6


def jpeg_with_exif(width: int, height: int) -> bytes:
    exif = Image.Exif()
    exif[ORIENTATION_TAG] = ROTATE_90_CW
    exif[GPS_TAG] = {1: "N", 2: (10.0, 46.0, 0.0)}
    buffer = BytesIO()
    Image.new("RGB", (width, height), (200, 40, 40)).save(
        buffer, "JPEG", exif=exif.tobytes()
    )
    return buffer.getvalue()


def opened(data: bytes) -> Image.Image:
    picture = Image.open(BytesIO(data))
    picture.load()
    return picture


@pytest.mark.parametrize(
    ("width", "expected"),
    [
        (100, [100]),
        (320, [320]),
        (700, [320, 640, 700]),
        (5000, [320, 640, 1080, 1600, 2400]),
    ],
)
def test_widths_never_enlarge_a_picture(width: int, expected: list[int]) -> None:
    assert images.target_widths(width) == expected


@pytest.mark.parametrize(
    ("wanted", "expected"),
    [(None, 1600), (1, 320), (320, 320), (321, 640), (1000, 1600), (9000, 1600)],
)
def test_pick_width_takes_the_smallest_that_covers(
    wanted: int | None, expected: int
) -> None:
    assert images.pick_width([320, 640, 1600], wanted) == expected


def test_pick_width_without_variants_is_none() -> None:
    assert images.pick_width([], 640) is None


def test_process_turns_the_picture_upright_and_drops_exif() -> None:
    result = images.process(jpeg_with_exif(400, 200))

    # Rotated by the EXIF orientation, so width and height swap.
    assert (result.width, result.height) == (200, 400)
    for data in result.variants.values():
        served = opened(data)
        assert served.format == "WEBP"
        assert not served.getexif()
        assert "exif" not in served.info


def test_process_makes_every_size_and_a_placeholder() -> None:
    buffer = BytesIO()
    Image.new("RGBA", (1200, 600), (0, 0, 0, 0)).save(buffer, "PNG")

    result = images.process(buffer.getvalue())

    assert sorted(result.variants) == [320, 640, 1080, 1200]
    assert opened(result.variants[640]).size == (640, 320)
    assert opened(result.variants[1200]).mode == "RGBA"
    assert result.placeholder.startswith("data:image/webp;base64,")
    assert len(result.placeholder) < 1000


def test_undecodable_bytes_are_rejected() -> None:
    with pytest.raises(images.ImageRejected):
        images.process(BROKEN_PNG)


def test_too_many_pixels_are_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(images, "MAX_PIXELS", 10)
    buffer = BytesIO()
    Image.new("RGB", (8, 6)).save(buffer, "PNG")

    with pytest.raises(images.ImageRejected):
        images.process(buffer.getvalue())


def test_variants_are_written_listed_and_removed(tmp_path: Path) -> None:
    asset_id = uuid.uuid7()

    variants.write_variants(tmp_path, asset_id, {640: b"a", 320: b"b"})

    assert variants.available_widths(tmp_path, asset_id) == [320, 640]
    assert variants.variant_path(tmp_path, asset_id, 640).read_bytes() == b"a"
    assert not list(variants.variant_dir(tmp_path, asset_id).glob("*.part"))
    variants.remove_variants(tmp_path, asset_id)
    assert variants.available_widths(tmp_path, asset_id) == []
