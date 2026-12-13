"""A stretch of outline drawn dashed (a hidden line, or a line partly covered by another
colour) is still outline: a chain of dashes running on from the line closes the part.
Expected values: the drawn square's own geometry (our drawing, 300 dpi)."""

import numpy as np
import pytest
from PIL import Image, ImageDraw

from balsa_vectorize.metrics import contour_error
from balsa_vectorize.trace import trace_sheet

DPI = 300
PX = DPI / 25.4


def sheet(dash_mm, gap_mm, side_mm=40.0, margin_mm=10.0, width_px=3):
    n = int((side_mm + 2 * margin_mm) * PX)
    im = Image.new("L", (n, n), 255)
    d = ImageDraw.Draw(im)
    a, b = margin_mm * PX, (margin_mm + side_mm) * PX
    d.line([(a, a), (a, b), (b, b), (b, a)], fill=0, width=width_px)  # three sides solid
    x = a  # the top side dashed, between solid stubs 5 mm long
    d.line([(b, a), (b - 5 * PX, a)], fill=0, width=width_px)
    d.line([(a, a), (a + 5 * PX, a)], fill=0, width=width_px)
    x = a + 5 * PX + gap_mm * PX
    while x < b - 5 * PX - gap_mm * PX:
        x1 = min(x + dash_mm * PX, b - 5 * PX - gap_mm * PX)
        d.line([(x, a), (x1, a)], fill=0, width=width_px)
        x = x1 + gap_mm * PX
    square = np.array([[a, a], [a, b], [b, b], [b, a]]) + 0.5  # pixel centres
    return np.asarray(im), square


@pytest.mark.parametrize("dash_mm, gap_mm", [(2.0, 0.8), (1.5, 0.6)])
def test_a_dashed_stretch_of_outline_closes_the_part(dash_mm, gap_mm):
    image, square = sheet(dash_mm, gap_mm)
    out = trace_sheet(image, dpi=DPI)
    assert len(out) == 1, len(out)
    loop = np.vstack([square, square[:1]])
    dense = np.vstack([np.linspace(loop[k], loop[k + 1], 400) for k in range(4)])
    e = contour_error(np.asarray(out[0]["outline_px"]) / PX, dense / PX)
    assert e["max_mm"] <= 0.15, e
