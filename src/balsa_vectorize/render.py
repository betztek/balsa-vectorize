"""Render part outlines to a sheet image, the way a plan drawing shows them."""

from PIL import Image, ImageDraw

MM_PER_IN = 25.4
LINE_MM = 0.3  # drawn line width (assumed typical plan pen width)
SUPERSAMPLE = 4  # draw at 4x, then area-average down: anti-aliased edges


def render_polylines(polylines, size, dpi, mm_to_px):
    """Closed polylines in part mm -> greyscale image. mm_to_px maps a point to sheet px."""
    k = SUPERSAMPLE
    big = Image.new("L", (size[0] * k, size[1] * k), 255)
    draw = ImageDraw.Draw(big)
    width = max(1, round(LINE_MM * dpi / MM_PER_IN * k))
    for pts in polylines:
        # Pillow puts integer coordinates at pixel centres; ours are at pixel corners.
        xy = [(u * k - 0.5, v * k - 0.5) for u, v in map(mm_to_px, pts + pts[:1])]
        draw.line(xy, fill=0, width=width, joint="curve")
    return big.resize(size, Image.BOX)
