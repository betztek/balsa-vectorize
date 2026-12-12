"""Render part outlines to a sheet image, the way a plan drawing shows them.

Strokes are drawn by exact coverage: a pixel's ink is 1 within half the line width of the
stroke and falls off linearly over one pixel, measured from the pixel's centre to the
nearest point of the stroke. Unlike Pillow's wide lines (off by up to 0.33 px depending on
direction), this is symmetric about the true line, which the ground truth depends on.
"""

import itertools
import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

MM_PER_IN = 25.4
LINE_MM = 0.3  # drawn line width (assumed typical plan pen width)
_CHUNK_PX = 16.0  # long segments are split so each pixel box stays small


def _stamp(cov, a, b, half):
    """Max-accumulate coverage of the capsule round segment a-b (sheet px) into cov."""
    rows, cols = cov.shape
    u0 = max(math.floor(min(a[0], b[0]) - half - 1), 0)
    u1 = min(math.ceil(max(a[0], b[0]) + half + 1), cols)
    v0 = max(math.floor(min(a[1], b[1]) - half - 1), 0)
    v1 = min(math.ceil(max(a[1], b[1]) + half + 1), rows)
    if u0 >= u1 or v0 >= v1:
        return
    uu, vv = np.meshgrid(np.arange(u0, u1) + 0.5, np.arange(v0, v1) + 0.5)
    d = b - a
    dd = float(d @ d)
    if dd > 0:
        t = np.clip(((uu - a[0]) * d[0] + (vv - a[1]) * d[1]) / dd, 0.0, 1.0)
    else:
        t = np.zeros_like(uu)
    dist = np.hypot(uu - (a[0] + t * d[0]), vv - (a[1] + t * d[1]))
    c = np.clip(half + 0.5 - dist, 0.0, 1.0)
    np.maximum(cov[v0:v1, u0:u1], c, out=cov[v0:v1, u0:u1])


def _stamp_polyline(cov, pts, half, closed):
    pts = np.asarray(pts, dtype=float)
    if closed:
        pts = np.vstack([pts, pts[:1]])
    if len(pts) == 1:
        pts = np.vstack([pts, pts])
    for a, b in itertools.pairwise(pts):
        n = max(1, math.ceil(np.hypot(*(b - a)) / _CHUNK_PX))
        for k in range(n):
            _stamp(cov, a + (b - a) * k / n, a + (b - a) * (k + 1) / n, half)


def render_sheet(size, dpi, strokes, hatch=(), hatch_line_mm=0.15, tone=None, rng=None):
    """Draw a sheet. All coordinates are sheet px (origin at the top-left pixel's corner).

    strokes: [(points, closed)] drawn at LINE_MM. hatch: [(polygon, holes, lines)], lines
    drawn at hatch_line_mm and kept only inside polygon and outside its holes.
    tone: {paper, ink, gradient, noise, blur_px}.
    """
    px_per_mm = dpi / MM_PER_IN
    cov = np.zeros((size[1], size[0]))
    for polygon, holes, lines in hatch:
        h = np.zeros_like(cov)
        for line in lines:
            _stamp_polyline(h, line, hatch_line_mm * px_per_mm / 2, closed=False)
        # Pillow puts integer coordinates at pixel centres; ours are at pixel corners.
        mask = Image.new("L", size, 0)
        draw = ImageDraw.Draw(mask)
        draw.polygon([(u - 0.5, v - 0.5) for u, v in polygon], fill=255)
        for hole in holes:
            draw.polygon([(u - 0.5, v - 0.5) for u, v in hole], fill=0)
        np.maximum(cov, h * (np.asarray(mask) > 0), out=cov)
    for pts, closed in strokes:
        _stamp_polyline(cov, pts, LINE_MM * px_per_mm / 2, closed)
    r = 1.0 - cov  # 1 = paper
    if tone is None:
        return Image.fromarray(np.rint(255 * r).astype(np.uint8))
    if tone.get("blur_px"):
        blurred = Image.fromarray(np.rint(255 * r).astype(np.uint8)).filter(
            ImageFilter.GaussianBlur(tone["blur_px"])
        )
        r = np.asarray(blurred, dtype=float) / 255.0
    u = (np.arange(size[0]) + 0.5) / size[0] - 0.5
    paper = tone["paper"] + tone.get("gradient", 0.0) * u[None, :]
    out = tone["ink"] + (paper - tone["ink"]) * r
    if tone.get("noise"):
        out = out + rng.normal(0.0, tone["noise"], out.shape)
    return Image.fromarray(np.clip(np.rint(out), 0, 255).astype(np.uint8))
