"""bv trace --notch-shape finds V notches (a strip set on edge, KK Cadet's leading edge).
Synthetic: a 25 x 12 mm block with a V for the 3/32 in sq. strip on edge in its top
edge, drawn and scanned as in test_notch_shape (200 dpi, 0.5 mm line, jitter, blur,
noise). Expected from the geometry: across the corners 2.38125 x sqrt(2) = 3.368 mm,
seated to its centre 1.684 mm deep."""

import math

import pytest
from test_notch_shape import STRINGER, make_sheet, trace

from balsa_vectorize.geometry import edge_frame

DIAG = 2.38125 * math.sqrt(2)


def v_block():
    return {
        "id": "v1", "label": "V1", "qty": 1, "mirror": False, "material": "balsa-1-8",
        "grain_deg": 0.0,
        "outline": {"start": [0.0, 0.0], "segments": [
            {"type": "line", "to": [25.0, 0.0]}, {"type": "line", "to": [25.0, 12.0]},
            {"type": "line", "to": [0.0, 12.0]}, {"type": "line", "to": [0.0, 0.0]}]},
        "features": [{"type": "notch", "mates": STRINGER, "across": "diagonal", "shape": "v",
                      "edge": 2, "position_mm": 12.5, "depth_mm": DIAG / 2}],
        "status": "generated", "flags": [],
    }


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_notch_shape_finds_a_v_notch(tmp_path, seed):
    sheet = make_sheet(tmp_path, seed, v_block())
    o = trace(sheet, "--notch-shape")
    assert len(o["notches"]) == 1, o.get("flags")
    (n,) = o["notches"]
    assert n.get("shape") == "v"
    assert n["mates"] == STRINGER and n["across"] == "diagonal"
    assert n["depth_mm"] == pytest.approx(DIAG / 2, abs=0.2)
    # The notch centre sits where it was drawn, mid-way along the top edge.
    segs = o["outline"]["segments"]
    seg = segs[n["edge"]]
    assert seg["type"] == "line"
    p0 = o["outline"]["start"] if n["edge"] == 0 else segs[n["edge"] - 1]["to"]
    centre, _, _ = edge_frame(tuple(p0), seg, n["position_mm"])
    assert math.hypot(centre[0] - 12.5, centre[1] - 12.0) <= 0.3


def test_mouth_on_a_straight_edge_keeps_the_outline():
    """A mouth in the middle of one line edge of a rectangle: that line is already the edge
    to cut from, so the outline stays as fitted (lines carry only their end points, which
    must not make the corners look nearer than the edge, nor fit a circle through three
    corners)."""
    import numpy as np

    from balsa_vectorize.notch import _smooth_at

    segs = [{"type": "line", "to": [25.0, 0.0]}, {"type": "line", "to": [25.0, 12.0]},
            {"type": "line", "to": [0.0, 12.0]}, {"type": "line", "to": [0.0, 0.0]}]
    got = _smooth_at(np.array([14.2, 12.0]), np.array([10.8, 12.0]), [0.0, 0.0], segs)
    assert got == segs


def scallop_block(sag):
    """The block with a round dip in its top edge, 4 mm across and `sag` deep: wider than
    the old closing disc (half the strip + 0.5 mm, 1.69 mm) but within a V's (2.88 mm)."""
    r = (4.0 + sag * sag) / (2 * sag)
    block = v_block()
    block["features"] = []
    block["outline"]["segments"] = [
        {"type": "line", "to": [25.0, 0.0]}, {"type": "line", "to": [25.0, 12.0]},
        {"type": "line", "to": [14.5, 12.0]},
        {"type": "arc", "to": [10.5, 12.0], "radius": r, "ccw": False, "large": False},
        {"type": "line", "to": [0.0, 12.0]}, {"type": "line", "to": [0.0, 0.0]}]
    return block


@pytest.mark.parametrize("sag", [1.0, 1.5, 2.0])
def test_a_round_dip_is_no_notch(tmp_path, sag):
    """The wider disc a V needs must not turn round dips into notches (rect or V)."""
    o = trace(make_sheet(tmp_path, 0, scallop_block(sag)), "--notch-shape")
    assert o["notches"] == [], o["notches"]
