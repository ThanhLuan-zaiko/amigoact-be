"""Turning an uploaded picture into the sizes the app serves.

Pure functions: bytes in, bytes out. No database and no disk, so they are unit tested.

Every served size is re-encoded from the decoded pixels, so EXIF data such as GPS
coordinates never leaves the server. The picture is turned upright from its EXIF
orientation first, then converted to sRGB, so phones and browsers show the same colors.
"""

import base64
from dataclasses import dataclass
from io import BytesIO

from PIL import Image, ImageCms, ImageFilter, ImageOps

# Widths the frontend asks for with ?w=. A picture is never made larger than it is.
WIDTHS = (320, 640, 1080, 1600, 2400)
MAX_PIXELS = 80_000_000
QUALITY = 82
PLACEHOLDER_WIDTH = 16
PLACEHOLDER_QUALITY = 40
FOCUS_GRID = 64
FOCUS_PULL = 0.7
NEUTRAL_FOCUS = (0.5, 0.4)
SRGB = ImageCms.createProfile("sRGB")


class ImageRejected(ValueError):
    """The bytes look like a picture but cannot be decoded, or it is far too large."""


@dataclass(frozen=True)
class Processed:
    width: int
    height: int
    # Width of each variant mapped to its WebP bytes.
    variants: dict[int, bytes]
    # A tiny blurred WebP as a data URI, shown while the real picture loads.
    placeholder: str
    # Guessed focal point (x, y), each from 0 to 1, measured from the top left.
    focus: tuple[float, float]


def target_widths(width: int) -> list[int]:
    """Every standard width below the picture's own, plus the largest it can fill."""
    widths = {size for size in WIDTHS if size < width}
    widths.add(min(width, WIDTHS[-1]))
    return sorted(widths)


def pick_width(available: list[int], wanted: int | None) -> int | None:
    """The smallest stored width that covers the request, or the largest one there is."""
    if not available:
        return None
    if wanted is None:
        return max(available)
    covering = [size for size in available if size >= wanted]
    return min(covering) if covering else max(available)


def scaled(picture: Image.Image, width: int) -> Image.Image:
    if width >= picture.width:
        return picture
    height = max(1, round(picture.height * width / picture.width))
    return picture.resize((width, height), Image.Resampling.LANCZOS)


def encode(picture: Image.Image, quality: int = QUALITY) -> bytes:
    # No exif or icc argument, so the output carries no metadata.
    buffer = BytesIO()
    picture.save(buffer, "WEBP", quality=quality, method=4)
    return buffer.getvalue()


def to_srgb(picture: Image.Image) -> Image.Image:
    profile = picture.info.get("icc_profile")
    if not profile:
        return picture
    try:
        source = ImageCms.ImageCmsProfile(BytesIO(profile))
        converted = ImageCms.profileToProfile(picture, source, SRGB)
    except ImageCms.PyCMSError, OSError:
        return picture
    return converted if converted is not None else picture


def upright(picture: Image.Image) -> Image.Image:
    turned = ImageOps.exif_transpose(picture)
    has_alpha = "A" in turned.getbands() or "transparency" in turned.info
    color = to_srgb(turned) if turned.mode in ("RGB", "RGBA", "CMYK") else turned
    return color.convert("RGBA" if has_alpha else "RGB")


def decode(data: bytes) -> Image.Image:
    try:
        with Image.open(BytesIO(data)) as source:
            if source.width * source.height > MAX_PIXELS:
                raise ImageRejected("too many pixels")
            # JPEG can decode at a reduced scale, which is much faster for big photos.
            source.draft("RGB", (WIDTHS[-1], WIDTHS[-1]))
            source.load()
            return upright(source)
    except (OSError, ValueError, Image.DecompressionBombError) as error:
        if isinstance(error, ImageRejected):
            raise
        raise ImageRejected(str(error)) from error


def guess_focus(picture: Image.Image) -> tuple[float, float]:
    """Where the detail is, as fractions of width and height from the top left.

    A cheap guess without face detection: the centre of edge energy on a 64 px copy,
    squared so strong detail (faces, people, text) outweighs smooth sky or wall. It is
    pulled part way toward a neutral point slightly above the middle, so one busy
    corner does not push every crop to the edge. People can correct it afterwards.
    """
    small = picture.convert("L")
    small.thumbnail((FOCUS_GRID, FOCUS_GRID))
    edges = small.filter(ImageFilter.FIND_EDGES)
    width, height = edges.size
    pixels = edges.tobytes()
    total = weighted_x = weighted_y = 0.0
    # The outer ring is skipped: FIND_EDGES marks the border of every picture.
    for row in range(1, height - 1):
        for column in range(1, width - 1):
            energy = float(pixels[row * width + column]) ** 2
            total += energy
            weighted_x += energy * (column + 0.5) / width
            weighted_y += energy * (row + 0.5) / height
    if total == 0:
        return NEUTRAL_FOCUS
    x = NEUTRAL_FOCUS[0] + (weighted_x / total - NEUTRAL_FOCUS[0]) * FOCUS_PULL
    y = NEUTRAL_FOCUS[1] + (weighted_y / total - NEUTRAL_FOCUS[1]) * FOCUS_PULL
    return round(x, 3), round(y, 3)


def process(data: bytes) -> Processed:
    picture = decode(data)
    variants: dict[int, bytes] = {}
    # Largest first, each size scaled from the one before, which is faster than
    # scaling every size from the full picture.
    source = picture
    for width in sorted(target_widths(picture.width), reverse=True):
        source = scaled(source, width)
        variants[width] = encode(source)
    tiny = encode(scaled(source, PLACEHOLDER_WIDTH), PLACEHOLDER_QUALITY)
    placeholder = "data:image/webp;base64," + base64.b64encode(tiny).decode("ascii")
    return Processed(
        picture.width, picture.height, variants, placeholder, guess_focus(source)
    )
