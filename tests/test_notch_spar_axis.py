"""Spar notches on a sloping edge: walls follow the drawn walls, not the edge's normal.

A rib's spar notches are drawn with walls square to the chord (the spars stand square to
the rib's datum), so on a top or bottom edge that slopes a few degrees the walls are not
square to the edge. The designer's cut file for the Jimmie Allen ribs has them exactly so
(walls along the rib's y axis, `reference/wing-ribs-1-16`, balsa-plans). Expected values
come from the synthetic geometry below: walls vertical, depth along them from the edge at
the notch centre line, width the strip's thickness (fit 0)."""

import math

import numpy as np
import pytest

from balsa_vectorize.notch import detect_notches
from balsa_vectorize.part import notch_geometry

W = 2.3812  # 3/32 in strip
D = 2.4
PLAN = {
    "materials": [{"id": "spar", "kind": "strip", "nominal_thickness_mm": W, "width_mm": W,
                   "grain": "length"}],
    "fit": {"default": {"fit_mm": 0.0, "kerf_mm": 0.0}},
}


def top(x):
    return 8.0 + 0.04 * (100.0 - x)  # rises 2.3 deg toward the leading edge


def bottom(x):
    return -0.035 * x  # falls 2.0 deg toward the trailing edge


def rib(top_notches=(70.0, 30.0), bottom_notches=(60.0,)):
    """Counterclockwise outline (y up) as straight segments, as the fitter gives them."""
    pts = [(0.0, 0.0)]
    for c in bottom_notches:  # travelled toward +x: notches rise into the part
        pts += [(c - W / 2, bottom(c - W / 2)), (c - W / 2, bottom(c) + D),
                (c + W / 2, bottom(c) + D), (c + W / 2, bottom(c + W / 2))]
    pts += [(100.0, bottom(100.0)), (100.0, top(100.0))]
    for c in top_notches:  # travelled toward -x: notches drop into the part
        pts += [(c + W / 2, top(c + W / 2)), (c + W / 2, top(c) - D),
                (c - W / 2, top(c) - D), (c - W / 2, top(c - W / 2))]
    pts += [(0.0, top(0.0))]
    return {"start": list(pts[0]),
            "segments": [{"type": "line", "to": list(p)} for p in pts[1:] + pts[:1]]}


def test_spar_notches_on_sloping_edges_keep_vertical_walls():
    found = detect_notches(rib(), PLAN)
    part = {"outline": found["outline"], "features": found["notches"]}
    geo = notch_geometry(part, PLAN)
    assert len(geo) == 3
    for g in geo:
        n = np.asarray(g["inward"])
        assert abs(math.degrees(math.atan2(n[0], abs(n[1])))) < 0.05  # walls vertical
        assert g["depth_mm"] == pytest.approx(D, abs=0.01)
        assert g["width_mm"] == pytest.approx(W)
    assert {f["mates"] for f in found["notches"]} == {"spar"}


def test_a_long_slot_follows_its_own_walls_when_its_mouth_is_skewed():
    # The Jimmie Allen tip rib's tip slot (balsa-plans, 2026-12-14): two prongs either side
    # of a slot 8 mm deep, the lower prong's tip 0.2 mm short of the upper's. The mouth
    # runs tip to tip, 7 deg off square to the slot; the slot itself is square to the
    # chord. Long walls give their own direction; the notch keeps it.
    s = W / 2
    pts = [(0.0, s), (8.0, s), (8.0, -s), (0.2, -s), (30.0, -3.0), (60.0, 0.0), (30.0, 3.0)]
    outline = {"start": list(pts[0]),
               "segments": [{"type": "line", "to": list(p)} for p in pts[1:] + pts[:1]]}
    found = detect_notches(outline, PLAN)
    part = {"outline": found["outline"], "features": found["notches"]}
    (g,) = notch_geometry(part, PLAN)
    n = np.asarray(g["inward"])
    assert math.degrees(math.atan2(n[1], n[0])) == pytest.approx(0.0, abs=0.05)
    assert g["depth_mm"] == pytest.approx(8.0 - 0.1, abs=0.01)  # from the mouth's centre


def flush_rib():
    """Notches drawn square to their own edge, flush to the surface (the usual way, as
    RF4 W1): two on the top edge, one on a bottom edge sloping 1.5 deg off the top's line,
    so all three walls lie within the shared-axis window of each other."""
    def notch_on(a, b, c, inward):
        u = (np.asarray(b) - np.asarray(a)) / math.dist(a, b)
        p = np.asarray(a) + u * c
        n = np.asarray(inward)
        return [tuple(p - u * W / 2), tuple(p - u * W / 2 + n * D),
                tuple(p + u * W / 2 + n * D), tuple(p + u * W / 2)]

    s = math.tan(math.radians(1.5))
    bot = ((0.0, 0.0), (100.0, -100.0 * s))
    ub = np.array([1.0, -s]) / math.hypot(1.0, s)
    pts = [bot[0], *notch_on(*bot, 60.0, (-ub[1], ub[0])), bot[1], (100.0, 10.0)]
    top = ((100.0, 10.0), (0.0, 10.0))
    pts += [*notch_on(*top, 30.0, (0.0, -1.0)), *notch_on(*top, 70.0, (0.0, -1.0)), top[1]]
    return {"start": list(pts[0]),
            "segments": [{"type": "line", "to": list(p)} for p in pts[1:] + pts[:1]]}


def test_notches_drawn_flush_to_their_edge_stay_square_to_it():
    # Owner (2026-12-14): spar notches are generally flush to the surface, as RF4 W1 draws
    # them; follow the drawing. A shared axis must not turn notches drawn square to their
    # own edge just because their walls agree within the window.
    found = detect_notches(flush_rib(), PLAN)
    assert len(found["notches"]) == 3
    assert all("angle_deg" not in f for f in found["notches"]), found["notches"]


def test_shape_path_keeps_flush_notches_square_too():
    # The same rule on the shape path (bv trace --notch-shape): walls measured from the
    # traced shape, square to their edge, stay square despite agreeing with each other.
    from shapely.geometry import Polygon

    from balsa_vectorize.notch import notches_from_shape, shape_notches

    outline = flush_rib()
    pts = [outline["start"]] + [s["to"] for s in outline["segments"][:-1]]
    filled, found = shape_notches(np.asarray(pts, float), PLAN)
    assert len(found) == 3
    ring = np.asarray(Polygon(filled).simplify(0.01).exterior.coords)[:-1]  # as fitted
    plain = {"start": ring[0].tolist(),
             "segments": [{"type": "line", "to": q.tolist()} for q in [*ring[1:], ring[0]]]}
    got = notches_from_shape(plain, found, PLAN)
    assert len(got["notches"]) == 3
    assert all("angle_deg" not in f for f in got["notches"]), got["notches"]
