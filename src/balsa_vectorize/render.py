"""Render part outlines to a sheet image, the way a plan drawing shows them."""

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

MM_PER_IN = 25.4
LINE_MM = 0.3  # drawn line width (assumed typical plan pen width)
SUPERSAMPLE = 4  # draw at 4x, then area-average down: anti-aliased edges


def _big(points_px):
    # Pillow puts integer coordinates at pixel centres; ours are at pixel corners.
    k = SUPERSAMPLE
    return [(u * k - 0.5, v * k - 0.5) for u, v in points_px]


def render_sheet(size, dpi, strokes, hatch=(), hatch_line_mm=0.15, tone=None, rng=None):
    """Draw a sheet. All coordinates are sheet px.

    strokes: [(points, closed)] drawn at LINE_MM. hatch: [(polygon, holes, lines)], lines
    drawn at hatch_line_mm and kept only inside polygon and outside its holes. tone: {paper, ink, gradient, noise, blur_px}.
    """
    k = SUPERSAMPLE
    big_size = (size[0] * k, size[1] * k)
    big = Image.new("L", big_size, 255)
    px_per_mm = dpi / MM_PER_IN
    for polygon, holes, lines in hatch:
        layer = Image.new("L", big_size, 255)
        draw = ImageDraw.Draw(layer)
        width = max(1, round(hatch_line_mm * px_per_mm * k))
        for line in lines:
            draw.line(_big(line), fill=0, width=width)
        mask = Image.new("L", big_size, 0)
        mask_draw = ImageDraw.Draw(mask)
        mask_draw.polygon(_big(polygon), fill=255)
        for hole in holes:
            mask_draw.polygon(_big(hole), fill=0)
        big = Image.composite(layer, big, mask)
    draw = ImageDraw.Draw(big)
    width = max(1, round(LINE_MM * px_per_mm * k))
    for pts, closed in strokes:
        pts = [tuple(p) for p in pts]
        xy = _big(pts + pts[:1] if closed else pts)
        if len(xy) == 1:
            xy = xy * 2
        draw.line(xy, fill=0, width=width, joint="curve")
    image = big.resize(size, Image.BOX)
    if tone is None:
        return image
    if tone.get("blur_px"):
        image = image.filter(ImageFilter.GaussianBlur(tone["blur_px"]))
    r = np.asarray(image, dtype=float) / 255.0
    u = (np.arange(size[0]) + 0.5) / size[0] - 0.5
    paper = tone["paper"] + tone.get("gradient", 0.0) * u[None, :]
    out = tone["ink"] + (paper - tone["ink"]) * r
    if tone.get("noise"):
        out = out + rng.normal(0.0, tone["noise"], out.shape)
    return Image.fromarray(np.clip(np.rint(out), 0, 255).astype(np.uint8))
