"""Focal point guess and storage rules. No database, no network."""

from typing import Any

import pytest
from PIL import Image, ImageDraw
from pydantic import ValidationError

from src.media import focus, images
from src.models.media import MediaAsset


def with_square(box: tuple[int, int, int, int]) -> Image.Image:
    """A plain grey picture with one busy checkered square: the only detail in it."""
    picture = Image.new("RGB", (400, 300), (128, 128, 128))
    draw = ImageDraw.Draw(picture)
    left, top, right, bottom = box
    for x in range(left, right, 6):
        for y in range(top, bottom, 6):
            if (x + y) // 6 % 2 == 0:
                draw.rectangle((x, y, x + 5, y + 5), fill=(0, 0, 0))
    return picture


def asset(metadata: dict[str, Any] | None) -> MediaAsset:
    return MediaAsset(owner_type="user", metadata_json=metadata)


def test_guess_moves_toward_the_detail() -> None:
    left_top = images.guess_focus(with_square((20, 20, 100, 100)))
    right_bottom = images.guess_focus(with_square((300, 200, 380, 280)))

    assert left_top[0] < 0.5 and left_top[1] < 0.4
    assert right_bottom[0] > 0.5 and right_bottom[1] > 0.4
    # Pulled toward the neutral point, so a corner never becomes the edge.
    assert all(0.1 < part < 0.9 for part in (*left_top, *right_bottom))


def test_flat_picture_uses_the_neutral_point() -> None:
    flat = Image.new("RGB", (200, 100), (10, 200, 10))

    assert images.guess_focus(flat) == images.NEUTRAL_FOCUS


def test_process_reports_a_guess() -> None:
    picture = with_square((300, 200, 380, 280))
    from io import BytesIO

    buffer = BytesIO()
    picture.save(buffer, "PNG")

    x, y = images.process(buffer.getvalue()).focus

    assert x > 0.5 and y > 0.4


def test_focus_of_reads_only_valid_points() -> None:
    assert focus.focus_of(asset({"focus": {"x": 0.25, "y": 1}})) == focus.Focus(
        x=0.25, y=1.0
    )
    for bad in (
        None,
        {},
        {"focus": "middle"},
        {"focus": {"x": 0.5}},
        {"focus": {"x": "0.5", "y": 0.5}},
        {"focus": {"x": 1.5, "y": 0.5}},
        {"focus": {"x": -0.1, "y": 0.5}},
    ):
        assert focus.focus_of(asset(bad)) is None
    assert focus.focus_of(None) is None


def test_with_focus_keeps_other_keys_and_records_the_source() -> None:
    before = {"placeholder": "data:x"}

    after = focus.with_focus(before, 0.12345, 0.9, focus.USER)

    assert after == {
        "placeholder": "data:x",
        "focus": {"x": 0.123, "y": 0.9},
        "focus_source": "user",
    }
    assert after is not before


@pytest.mark.parametrize(
    "body",
    [
        {"x": 1.01, "y": 0.5},
        {"x": -0.01, "y": 0.5},
        {"x": "0.5", "y": 0.5},
        {"x": True, "y": 0.5},
        {"x": 0.5},
        {"x": 0.5, "y": 0.5, "source": "user"},
    ],
)
def test_focus_request_refuses_bad_bodies(body: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        focus.FocusRequest.model_validate(body)


def test_focus_request_accepts_the_corners() -> None:
    assert focus.FocusRequest.model_validate({"x": 0, "y": 1}).y == 1
