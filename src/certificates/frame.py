"""The built-in frame of a certificate whose template has no background picture.

A double teal border with corner marks, the issuing organization and the title
at the top, short phrases around the recipient's name, and at the bottom the
issuer on the left and a QR code of the verification page on the right. The
five placed texts stay where the template puts them; the phrases follow the name.

The web and app previews draw the same frame from amigoact-fe
src/lib/certificateFrame.ts. Keep the numbers here and there in step.
Coordinates are points from the top left of the A4 landscape page.
"""

from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.colors import Color, HexColor
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfgen.canvas import Canvas

from src.certificates.template_schemas import Layout

PAGE_WIDTH, PAGE_HEIGHT = landscape(A4)
REGULAR = "BeVietnamPro"
BOLD = "BeVietnamPro-Bold"

TEAL = HexColor("#0f766e")
TEAL_DARK = HexColor("#115e59")
MUTED = HexColor("#64748b")
RULE = HexColor("#cbd5e1")
INK = HexColor("#0f172a")

OUTER_INSET = 18.0
OUTER_STROKE = 2.4
INNER_INSET = 26.0
INNER_STROKE = 0.8
CORNER_INSET = 34.0
CORNER_LENGTH = 30.0
CORNER_STROKE = 1.6

# Vertical places as fractions of the page height.
ISSUER_TOP_Y = 0.14
TITLE_Y = 0.225
SUBTITLE_Y = 0.295
SIGN_LINE_Y = 0.775
ISSUER_LABEL_Y = 0.805
ISSUER_NAME_Y = 0.845
QR_Y = 0.795

ISSUER_TOP_SIZE = 10.0
ISSUER_TOP_SPACING = 1.5
TITLE_SIZE = 38.0
TITLE_SPACING = 4.0
SUBTITLE_SIZE = 12.0
SUBTITLE_SPACING = 3.0
# The short rules beside the subtitle: their inner end from the center, and length.
SUBTITLE_RULE_GAP = 110.0
SUBTITLE_RULE_LENGTH = 50.0
PHRASE_SIZE = 12.0
CONNECTOR_SIZE = 11.0
# Space between the intro phrase and the top of the name.
INTRO_GAP = 16.0
# The connector needs this much room between the name and the activity.
CONNECTOR_ROOM = 8.0
ISSUER_X = 0.2
SIGN_HALF = 70.0
ISSUER_LABEL_SIZE = 9.0
ISSUER_NAME_SIZE = 11.0
QR_X = 0.8
QR_SIZE = 58.0
QR_CAPTION_SIZE = 8.0
QR_CAPTION_GAP = 10.0
# Widest share of the page width for the organization name at the top and bottom.
ISSUER_TOP_MAX = 0.7
ISSUER_NAME_MAX = 0.3
MIN_SIZE = 6.0

# Vietnamese, written as escapes because code stays ASCII.
TITLE = "CH\u1ee8NG NH\u1eacN"
SUBTITLE = "T\xccNH NGUY\u1ec6N VI\xcaN"
INTRO = "Tr\xe2n tr\u1ecdng trao t\u1eb7ng"
CONNECTOR = "\u0111\xe3 tham gia ho\u1ea1t \u0111\u1ed9ng"
ISSUER_LABEL = "\u0110\u01a1n v\u1ecb c\u1ea5p"
QR_CAPTION = "Qu\xe9t \u0111\u1ec3 x\xe1c minh"


def intro_y(layout: Layout) -> float:
    """The middle of "Tran trong trao tang", just above the name."""
    name_y = layout.name.y / 100 * PAGE_HEIGHT
    return name_y - layout.name.size * 0.5 - INTRO_GAP


def connector_y(layout: Layout) -> float | None:
    """The middle of the gap between the name and the activity, or None when the
    activity is not below the name with room for the phrase."""
    name_bottom = layout.name.y / 100 * PAGE_HEIGHT + layout.name.size * 0.5
    activity_top = layout.activity.y / 100 * PAGE_HEIGHT - layout.activity.size * 0.5
    if activity_top - name_bottom < CONNECTOR_SIZE + CONNECTOR_ROOM:
        return None
    return (name_bottom + activity_top) / 2


def spaced_width(text: str, font: str, size: float, spacing: float) -> float:
    return pdfmetrics.stringWidth(text, font, size) + spacing * max(len(text) - 1, 0)


def fitted(
    text: str, font: str, size: float, spacing: float, max_width: float
) -> float:
    """The largest size up to `size` at which the spaced text fits."""
    width = spaced_width(text, font, size, spacing)
    if width <= max_width:
        return size
    return max(MIN_SIZE, size * max_width / width)


def _text(
    canvas: Canvas,
    text: str,
    x: float,
    y: float,
    font: str,
    size: float,
    color: Color,
    spacing: float = 0.0,
) -> None:
    """Centered on x, with y the middle of the line from the top of the page."""
    canvas.setFont(font, size)
    canvas.setFillColor(color)
    canvas.drawCentredString(x, PAGE_HEIGHT - y - size * 0.35, text, charSpace=spacing)


def _line(canvas: Canvas, x1: float, y1: float, x2: float, y2: float) -> None:
    canvas.line(x1, PAGE_HEIGHT - y1, x2, PAGE_HEIGHT - y2)


def _border(canvas: Canvas) -> None:
    canvas.setStrokeColor(TEAL)
    for inset, stroke in ((OUTER_INSET, OUTER_STROKE), (INNER_INSET, INNER_STROKE)):
        canvas.setLineWidth(stroke)
        canvas.rect(inset, inset, PAGE_WIDTH - 2 * inset, PAGE_HEIGHT - 2 * inset)
    canvas.setLineWidth(CORNER_STROKE)
    left, right = CORNER_INSET, PAGE_WIDTH - CORNER_INSET
    top, bottom = CORNER_INSET, PAGE_HEIGHT - CORNER_INSET
    for x, y, dx, dy in (
        (left, top, 1, 1),
        (right, top, -1, 1),
        (left, bottom, 1, -1),
        (right, bottom, -1, -1),
    ):
        _line(canvas, x, y, x + dx * CORNER_LENGTH, y)
        _line(canvas, x, y, x, y + dy * CORNER_LENGTH)


def _header(canvas: Canvas, issuer: str | None) -> None:
    center = PAGE_WIDTH / 2
    if issuer:
        top = issuer.upper()
        size = fitted(
            top,
            REGULAR,
            ISSUER_TOP_SIZE,
            ISSUER_TOP_SPACING,
            PAGE_WIDTH * ISSUER_TOP_MAX,
        )
        _text(
            canvas,
            top,
            center,
            ISSUER_TOP_Y * PAGE_HEIGHT,
            REGULAR,
            size,
            MUTED,
            ISSUER_TOP_SPACING,
        )
    _text(
        canvas,
        TITLE,
        center,
        TITLE_Y * PAGE_HEIGHT,
        BOLD,
        TITLE_SIZE,
        TEAL_DARK,
        TITLE_SPACING,
    )
    subtitle_y = SUBTITLE_Y * PAGE_HEIGHT
    _text(
        canvas,
        SUBTITLE,
        center,
        subtitle_y,
        REGULAR,
        SUBTITLE_SIZE,
        TEAL,
        SUBTITLE_SPACING,
    )
    canvas.setStrokeColor(TEAL)
    canvas.setLineWidth(INNER_STROKE)
    for side in (-1, 1):
        start = center + side * SUBTITLE_RULE_GAP
        _line(
            canvas, start, subtitle_y, start + side * SUBTITLE_RULE_LENGTH, subtitle_y
        )


def _phrases(canvas: Canvas, layout: Layout) -> None:
    x = layout.name.x / 100 * PAGE_WIDTH
    _text(canvas, INTRO, x, intro_y(layout), REGULAR, PHRASE_SIZE, MUTED)
    middle = connector_y(layout)
    if middle is not None:
        _text(canvas, CONNECTOR, x, middle, REGULAR, CONNECTOR_SIZE, MUTED)


def _issuer(canvas: Canvas, issuer: str) -> None:
    x = ISSUER_X * PAGE_WIDTH
    canvas.setStrokeColor(RULE)
    canvas.setLineWidth(0.6)
    line_y = SIGN_LINE_Y * PAGE_HEIGHT
    _line(canvas, x - SIGN_HALF, line_y, x + SIGN_HALF, line_y)
    _text(
        canvas,
        ISSUER_LABEL,
        x,
        ISSUER_LABEL_Y * PAGE_HEIGHT,
        REGULAR,
        ISSUER_LABEL_SIZE,
        MUTED,
    )
    size = fitted(issuer, BOLD, ISSUER_NAME_SIZE, 0.0, PAGE_WIDTH * ISSUER_NAME_MAX)
    _text(canvas, issuer, x, ISSUER_NAME_Y * PAGE_HEIGHT, BOLD, size, INK)


def _qr(canvas: Canvas, url: str) -> None:
    widget = QrCodeWidget(url, barLevel="M", barBorder=0)
    left, bottom, right, top = widget.getBounds()
    width, height = right - left, top - bottom
    drawing = Drawing(
        QR_SIZE, QR_SIZE, transform=[QR_SIZE / width, 0, 0, QR_SIZE / height, 0, 0]
    )
    widget.barFillColor = INK
    drawing.add(widget)
    x = QR_X * PAGE_WIDTH
    center_y = QR_Y * PAGE_HEIGHT
    renderPDF.draw(
        drawing, canvas, x - QR_SIZE / 2, PAGE_HEIGHT - center_y - QR_SIZE / 2
    )
    caption_y = center_y + QR_SIZE / 2 + QR_CAPTION_GAP
    _text(canvas, QR_CAPTION, x, caption_y, REGULAR, QR_CAPTION_SIZE, MUTED)


def draw_frame(
    canvas: Canvas, layout: Layout, issuer: str | None, verify_url: str | None
) -> None:
    """Everything of the frame but the five placed texts."""
    _border(canvas)
    _header(canvas, issuer)
    _phrases(canvas, layout)
    if issuer:
        _issuer(canvas, issuer)
    if verify_url:
        _qr(canvas, verify_url)
