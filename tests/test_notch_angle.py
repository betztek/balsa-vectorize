"""Notch `angle_deg` (part-model.md): walls turned from the edge's inward normal.

Expected corners come from the definition: on the edge y = 0 travelled toward +x (inward
+y), a notch at x = 10, width 2, depth 4, turned 20 deg counterclockwise has walls along
n = (-sin 20, cos 20), offset +-1 along t = (cos 20, sin 20) from the centre line; the
mouth corners are where the walls cross y = 0, the floor corners centre + n * 4 +- t."""

import math

import numpy as np
import pytest

from balsa_vectorize.geometry import cut_notches, flatten
from balsa_vectorize.part import notch_geometry

A = math.radians(20.0)
N = (-math.sin(A), math.cos(A))
T = (math.cos(A), math.sin(A))
SQUARE = {"start": [0.0, 0.0], "segments": [
    {"type": "line", "to": [20.0, 0.0]},
    {"type": "line", "to": [20.0, 20.0]},
    {"type": "line", "to": [0.0, 20.0]},
    {"type": "line", "to": [0.0, 0.0]},
]}


def corners():
    out = []
    for s in (-1, 1):
        q = (10.0 + s * T[0], s * T[1])  # on the wall, level with the centre line's start
        k = -q[1] / N[1]  # along the wall to y = 0
        out.append((q[0] + k * N[0], 0.0))
        out.append((10.0 + s * T[0] + 4 * N[0], s * T[1] + 4 * N[1]))
    ma, fa, mb, fb = out
    return [ma, fa, fb, mb]


def test_turned_notch_corners_follow_the_definition():
    segs = cut_notches(SQUARE["start"], SQUARE["segments"], [(0, 10.0, 4.0, 2.0, 20.0)])
    got = [tuple(s["to"]) for s in segs[:4]]
    for g, e in zip(got, corners(), strict=True):
        assert g == pytest.approx(e, abs=1e-9)


def test_turned_notch_on_an_arc_has_parallel_walls():
    arc = {"start": [10.0, 0.0], "segments": [
        {"type": "arc", "to": [0.0, 10.0], "radius": 10.0, "ccw": True, "large": False},
        {"type": "line", "to": [0.0, 0.0]},
        {"type": "line", "to": [10.0, 0.0]},
    ]}
    segs = cut_notches(arc["start"], arc["segments"], [(0, 7.0, 2.0, 1.5, -15.0)])
    ma, fa, fb, mb = (segs[k]["to"] for k in range(4))
    wa = (fa[0] - ma[0], fa[1] - ma[1])
    wb = (fb[0] - mb[0], fb[1] - mb[1])
    assert wa[0] * wb[1] - wa[1] * wb[0] == pytest.approx(0.0, abs=1e-9)  # parallel
    floor = (fb[0] - fa[0], fb[1] - fa[1])
    assert floor[0] * wa[0] + floor[1] * wa[1] == pytest.approx(0.0, abs=1e-9)  # square
    assert math.hypot(*floor) == pytest.approx(1.5)
    assert len(flatten(arc["start"], segs)) > 10


def test_notch_geometry_turns_the_inward_direction():
    part = {"outline": SQUARE, "features": [
        {"type": "notch", "mates": None, "measured_width_mm": 2.0, "edge": 0,
         "position_mm": 10.0, "depth_mm": 4.0, "angle_deg": 20.0}]}
    (g,) = notch_geometry(part, {"materials": [], "fit": {"default": {"fit_mm": 0.0}}})
    assert g["inward"] == pytest.approx(list(N))
    assert g["centre"] == pytest.approx([10.0, 0.0])


def test_a_turned_notch_near_an_edge_end_is_checked_as_turned():
    """The tracer keeps a notch only if it can be cut: that check must use its angle. At
    x = 18.9 a square 2 mm notch fits the 20 mm edge (17.9 to 19.9); turned 40 deg its
    mouth runs 18.9 +- 1.31 mm, off the edge's end, where the next edge turns up."""
    from balsa_vectorize.notch import _features

    plan = {"materials": [{"id": "s", "kind": "strip", "nominal_thickness_mm": 2.0,
                           "width_mm": 2.0}], "fit": {"default": {"fit_mm": 0.0}}}
    walls = np.array([-math.sin(math.radians(40)), math.cos(math.radians(40))])
    # On the bottom edge of SQUARE, mouth corners where 40 deg walls 2 mm apart cross y = 0.
    half = 1.0 / math.cos(math.radians(40))
    m0, m1 = np.array([18.9 - half, 0.0]), np.array([min(18.9 + half, 20.0), 0.0])
    m0[0] = 18.9 - (m1[0] - 18.9)  # keep the mouth centred on the edge
    got = _features([(m0, m1, 1.0, 2.0, walls)], SQUARE["start"],
                    [dict(s) for s in SQUARE["segments"]], plan)
    turned = [n for n in got["notches"] if n.get("angle_deg")]
    for n in turned:
        cut_notches(SQUARE["start"], SQUARE["segments"],
                    [(n["edge"], n["position_mm"], n["depth_mm"], 2.0, n["angle_deg"])])


def test_walls_turned_to_the_edge_are_refused():
    with pytest.raises(ValueError):
        cut_notches(SQUARE["start"], SQUARE["segments"], [(0, 10.0, 4.0, 2.0, 85.0)])
