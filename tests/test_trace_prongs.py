"""Thin prongs: a slot cut into a part's end leaves two prongs; where a prong is thinner
than the drawn line, its outer line and the slot's line merge into solid ink. That ink is
the part's material, not a line touching the outline from outside.

The Jimmie Allen tip rib (balsa-plans, 2026-12-14) has such a slot at its tip: the prongs
were cut off where their lines merged, leaving the outline running into the slot. Truth
here is the synthetic outline drawn; the raw trace (no fitting) is compared away from the
sharp trailing edge, which only the fitter restores.

Prongs from half the line's thickness (0.15 mm under a 0.3 mm line; the Jimmie Allen tip's
are about 0.6 of theirs). Thinner ones merge into ink too close to one line's thickness to
tell from a leader at 600 dpi, and are still cut off."""

import numpy as np
import pytest

from balsa_vectorize.metrics import distances_to, resample
from balsa_vectorize.render import LINE_MM, render_sheet
from balsa_vectorize.trace import trace_sheet

DPI = 600
K = DPI / 25.4
OX, OY = 5.0, 10.0


def tip_rib(slot, prong, depth):
    """Closed centreline (mm, y up): a slot `2 slot` wide and `depth` deep into the
    pointed end; each prong is `prong` thick at 0.6 x depth, 0 at its tip."""
    return np.array([
        (0, slot), (0.6 * depth, slot + prong), (depth + 8, slot + 1.5), (40, 2.5), (60, 1.0),
        (70, 0), (60, -1.0), (40, -2.5), (depth + 8, -slot - 1.5), (0.6 * depth, -slot - prong),
        (0, -slot), (depth, -slot), (depth, slot),
    ])


@pytest.mark.parametrize("prong", [0.15, 0.2, 0.25])
def test_prongs_thinner_than_the_line_are_kept(prong):
    truth = tip_rib(0.7, prong, 10.0)
    px = [((x + OX) * K, (OY - y) * K) for x, y in truth]
    image = render_sheet((int(80 * K), int(20 * K)), DPI, [(px, True)])
    (part,) = trace_sheet(image, DPI)
    o = np.asarray(part["outline_px"])
    traced = np.c_[o[:, 0] / K - OX, OY - o[:, 1] / K]
    front = resample(truth, 0.05)
    front = front[front[:, 0] < 30]
    # Prong tips: the line's round cap and the level set leave about half a line short.
    assert distances_to(front, traced).max() <= LINE_MM
    assert any("prong" in f for f in part["flags"])
