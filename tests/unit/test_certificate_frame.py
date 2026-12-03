"""The built-in certificate frame: its places, its texts, and when it is drawn."""

from io import BytesIO
from typing import Any

import pytest

from src.certificates import frame, pdf
from src.certificates.frame import (
    CONNECTOR,
    INTRO,
    ISSUER_LABEL,
    PAGE_HEIGHT,
    QR_CAPTION,
    SUBTITLE,
    TITLE,
    connector_y,
    draw_frame,
    fitted,
    intro_y,
)
from src.certificates.pdf import PrintedTexts, render_pdf, verify_url
from src.certificates.template_schemas import Layout, Placement
from tests.pdf_helpers import picture_bytes

TEXTS = PrintedTexts(
    name="Nguyen Van A",
    activity="Don rac",
    hours=pdf.hours_text(3),
    date="03/12/2026",
    serial="AMG-ABCD-EFGH-2345",
)


class RecordingCanvas(pdf.Canvas):
    """A real canvas that also keeps every centered text it draws."""

    def __init__(self) -> None:
        super().__init__(BytesIO())
        self.texts: list[str] = []

    def drawCentredString(
        self, x: float, y: float, text: str, *args: Any, **kwargs: Any
    ) -> None:
        self.texts.append(text)
        super().drawCentredString(x, y, text, *args, **kwargs)


def drawn(layout: Layout, issuer: str | None, url: str | None) -> list[str]:
    pdf._register_fonts()
    canvas = RecordingCanvas()
    draw_frame(canvas, layout, issuer, url)
    return canvas.texts


def test_the_intro_sits_above_the_name_and_the_connector_below_it() -> None:
    layout = Layout()
    name_y = layout.name.y / 100 * PAGE_HEIGHT
    activity_y = layout.activity.y / 100 * PAGE_HEIGHT
    middle = connector_y(layout)

    assert intro_y(layout) == pytest.approx(name_y - layout.name.size / 2 - 16)
    assert middle is not None
    assert (
        name_y + layout.name.size / 2 < middle < activity_y - layout.activity.size / 2
    )


def test_no_connector_without_room_below_the_name() -> None:
    close = Layout(activity=Placement(x=50, y=50, size=18))
    above = Layout(activity=Placement(x=50, y=30, size=18))

    assert connector_y(close) is None
    assert connector_y(above) is None


def test_long_organization_names_shrink() -> None:
    pdf._register_fonts()
    assert fitted("Nhom", frame.REGULAR, 10, 1.5, 500) == 10
    assert fitted("Nhom rat dai " * 30, frame.REGULAR, 10, 1.5, 500) < 10


def test_full_frame_names_the_issuer_and_the_qr() -> None:
    texts = drawn(Layout(), "Nhom Xanh", "https://a.vn/certificates/verify/AMG-1")

    assert texts == [
        "NHOM XANH",
        TITLE,
        SUBTITLE,
        INTRO,
        CONNECTOR,
        ISSUER_LABEL,
        "Nhom Xanh",
        QR_CAPTION,
    ]


def test_frame_without_issuer_or_address_keeps_the_title_and_phrases() -> None:
    layout = Layout(activity=Placement(x=50, y=30, size=18))

    assert drawn(layout, None, None) == [TITLE, SUBTITLE, INTRO]


def test_verify_address_drops_a_trailing_slash() -> None:
    assert (
        verify_url("https://a.vn/", "AMG-1") == "https://a.vn/certificates/verify/AMG-1"
    )


def test_the_frame_is_drawn_only_without_a_background(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[Any, ...]] = []
    monkeypatch.setattr(pdf, "draw_frame", lambda *args: calls.append(args))

    render_pdf(TEXTS, Layout(), None, issuer="Nhom", verify_url="https://a.vn/x")
    render_pdf(TEXTS, Layout(), picture_bytes("PNG"), issuer="Nhom")

    assert len(calls) == 1
    assert calls[0][2:] == ("Nhom", "https://a.vn/x")
